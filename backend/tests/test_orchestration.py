from app import ai
from app.crud import session
from app.main import app
from app.orchestration import orchestrate, allowed, reconcile_schedule, agent_catalog
from test_records import client, make_record


def test_catalog_and_selective_coordination(client):
    user = make_record(client, "users")["id"]
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    calls = []
    def generator(task, instruction, context, validate_output=None):
        calls.append((task, context))
        if task == "agent_route":
            value = {"agents": ["planning", "planning"], "intent": "add task"}
        elif task == "agent_report":
            value = {"summary": "A task", "proposals": [
                {"kind": "task", "title": "Read", "payload": {"title": "Read", "duration_minutes": 30}},
                {"kind": "task", "title": "Read again", "payload": {"title": "Read", "duration_minutes": 30}}]}
        else:
            value = {"answer": "Review the task", "selected_ids": ["proposal-1"]}
        parsed = ai.SCHEMAS[task].model_validate(value)
        if validate_output:
            validate_output(parsed)
        return {"status": "proposed", "proposal": parsed.model_dump(mode="json"), "attempts": []}
    def prepare(db, user, kind, payload):
        return {**payload, "status": "open"}, {}
    try:
        result = orchestrate(db, user, "UTC", {"history": []}, prepare, generator)
    finally:
        dependency.close()
    assert [c[0] for c in calls] == ["agent_route", "agent_report", "agent_supervise"]
    records = calls[1][1]["agent"]["data"]["records"]
    assert "availability" in records and "fitness_profiles" not in records
    assert len(result["proposal"]["proposals"]) == 1
    assert result["orchestration"]["agents"][0]["agent"] == "planning"
    assert client.get("/records/planning_tasks", params={"user_id": user}).json() == []
    assert {a["id"] for a in agent_catalog()} == {"academic", "fitness", "office", "planning", "supervisor"}


def test_agent_permission_failure_uses_compatible_fallback():
    calls = []
    def transport(model, prompt, schema):
        calls.append(model.provider)
        kind = "schedule" if len(calls) == 1 else "academic"
        return ('{"summary":"Plan","proposals":[{"kind":"' + kind + '","title":"Plan","payload":{}}]}', {})
    result = ai.generate("agent_report", "Study", {"agent": {}}, transport=transport,
        available={"groq", "gemini"}, validate_output=lambda report: [allowed("academic", p) for p in report.proposals])
    assert result["status"] == "proposed"
    assert len(calls) == 2
    assert result["attempts"][0]["error"] == "ValueError"


def test_schedule_reconciliation_rejects_uncovered_study():
    plans = [{"kind": "academic", "payload": {"proposal": {"blocks": [
        {"day": "2027-01-04", "minutes": 45}]}}}]
    schedule = {"blocks": [{"area": "university", "start": "2027-01-04T09:00:00",
                            "end": "2027-01-04T09:30:00"}]}
    assert not reconcile_schedule(plans, schedule)
    schedule["blocks"][0]["end"] = "2027-01-04T10:00:00"
    assert reconcile_schedule(plans, schedule)


def test_followups_are_consolidated_and_facts_require_a_request(client):
    user = make_record(client, "users")["id"]
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    def generator(task, instruction, context, validate_output=None):
        values = {
            "agent_route": {"agents": ["planning"], "intent": "Plan", "questions": ["When?"]},
            "agent_report": {"summary": "Planning", "questions": ["When?", "Where?", "How long?"],
                "proposals": [{"kind": "fact", "title": "Morning preference",
                    "payload": {"operation": "create", "values": {"category": "preference",
                        "content": "Mornings", "certainty": "inferred"}}}]},
            "agent_supervise": {"answer": "Please clarify.", "selected_ids": [],
                "questions": ["When?", "How long?", "Which days?", "Where?", "What first?", "Anything else?"]}}
        if task == "agent_supervise" and context["supervision"]["candidates"]:
            values[task]["selected_ids"] = ["proposal-1"]
        parsed = ai.SCHEMAS[task].model_validate(values[task])
        if validate_output:
            validate_output(parsed)
        return {"status": "proposed", "proposal": parsed.model_dump(mode="json"), "attempts": []}
    def prepare(db, user, kind, payload):
        return payload, {}
    try:
        result = orchestrate(db, user, "UTC", {"history": [
            {"role": "user", "text": "I prefer mornings. Help plan my week."}]}, prepare, generator)
        assert result["proposal"]["proposals"] == []
        assert len(result["proposal"]["questions"]) == 5
        assert len(set(result["proposal"]["questions"])) == 5
        requested = orchestrate(db, user, "UTC", {"history": [
            {"role": "user", "text": "Remember my preference for mornings."}]}, prepare, generator)
        assert requested["proposal"]["proposals"][0]["kind"] == "fact"
    finally:
        dependency.close()

def test_chat_uses_supervisor_and_approval(client, monkeypatch):
    from app import conversation_routes
    user = make_record(client, "users")["id"]
    def generator(task, instruction, context, validate_output=None):
        values = {
            "agent_route": {"agents": ["planning"], "intent": "Create task"},
            "agent_report": {"summary": "Reading task", "proposals": [
                {"kind": "task", "title": "Read", "payload": {"title": "Read", "duration_minutes": 30}}]},
            "agent_supervise": {"answer": "Review the task.", "selected_ids": ["proposal-1"]}}
        parsed = ai.SCHEMAS[task].model_validate(values[task])
        if validate_output:
            validate_output(parsed)
        return {"status": "proposed", "proposal": parsed.model_dump(mode="json"), "attempts": []}
    monkeypatch.setattr(conversation_routes, "orchestrate",
        lambda db, user, zone, context, prepare: orchestrate(db, user, zone, context, prepare, generator))
    id = client.post("/conversations", json={"user_id": user}).json()["id"]
    response = client.post(f"/conversations/{id}/messages", json={"user_id": user, "text": "Add reading"})
    assert response.status_code == 200
    message = response.json()["messages"][-1]
    assert message["details"]["orchestration"]["agents"][0]["agent"] == "planning"
    assert len(message["actions"]) == 1
    assert client.get("/records/planning_tasks", params={"user_id": user}).json() == []
    base = f"/conversations/{id}/actions/{message['actions'][0]['id']}"
    assert client.post(base + "/preview", json={"user_id": user, "payload": message["actions"][0]["payload"]}).status_code == 200
    assert client.post(base + "/approve", json={"user_id": user, "confirmed": True}).status_code == 200
