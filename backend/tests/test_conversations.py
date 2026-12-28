from io import BytesIO
from test_records import client, make_record
from app import conversation_routes

def mock_reply(monkeypatch, generate):
    def orchestrate(db, user, zone, context, prepare):
        result = generate("conversation", "", context)
        return {**result, "orchestration": {"agents": [], "supervisor": "complete"}}
    monkeypatch.setattr(conversation_routes, "orchestrate", orchestrate)

def test_conversation_proposal_requires_preview_and_approval(client, monkeypatch):
    user = make_record(client, "users")["id"]
    def generate(*args, **kwargs):
        return {"status": "proposed", "attempts": [], "proposal": {
            "answer": "Here is a task to review.", "intent": "create task", "modules": ["personal"],
            "fields": [{"label": "Duration", "value": "30 minutes"}], "questions": [],
            "proposals": [{"kind": "task", "title": "Read notes",
                           "payload": {"title": "Read notes", "duration_minutes": 30, "status": "open"}}]}}
    mock_reply(monkeypatch, generate)
    thread = client.post("/conversations", json={"user_id": user}).json()
    id = thread["id"]
    response = client.post(f"/conversations/{id}/messages", json={
        "user_id": user, "text": "Create a 30 minute reading task", "timezone": "UTC"})
    assert response.status_code == 200
    action = response.json()["messages"][-1]["actions"][0]
    base = f"/conversations/{id}/actions/{action['id']}"
    assert client.get(f"/records/planning_tasks?user_id={user}").json() == []
    assert client.post(base + "/approve", json={"user_id": user, "confirmed": True}).status_code == 409
    edited = {**action["payload"], "duration_minutes": 45}
    assert client.post(base + "/preview", json={"user_id": user, "payload": edited}).status_code == 200
    assert client.post(base + "/approve", json={"user_id": user}).status_code == 409
    assert client.post(base + "/approve", json={"user_id": user, "confirmed": True}).status_code == 200
    records = client.get(f"/records/planning_tasks?user_id={user}").json()
    assert len(records) == 1 and records[0]["duration_minutes"] == 45
    assert client.post(base + "/approve", json={"user_id": user, "confirmed": True}).status_code == 409
    assert len(client.get(f"/conversations/{id}?user_id={user}").json()["messages"]) == 2

def test_attachment_and_failed_response_retry(client, monkeypatch):
    user = make_record(client, "users")["id"]
    id = client.post("/conversations", json={"user_id": user}).json()["id"]
    attachment = client.post(f"/conversations/{id}/attachments", data={"user_id": user},
        files={"file": ("notes.txt", BytesIO(b"Exam on Friday"), "text/plain")}).json()
    mock_reply(monkeypatch, lambda *a, **kw: {"status": "failed", "attempts": []})
    response = client.post(f"/conversations/{id}/messages", json={"user_id": user, "text": "Review notes",
        "attachment_ids": [attachment["id"]]})
    assert response.status_code == 503
    saved = client.get(f"/conversations/{id}?user_id={user}").json()
    assert saved["attachments"][0]["message_id"] == saved["messages"][0]["id"]
    mock_reply(monkeypatch, lambda *a, **kw: {
        "status": "proposed", "attempts": [], "proposal": {"answer": "Which subject?",
            "intent": "study", "modules": ["academic"], "fields": [], "questions": ["Which subject?"], "proposals": []}})
    response = client.post(f"/conversations/{id}/retry", json={"user_id": user})
    assert response.status_code == 200
    assert response.json()["messages"][-1]["details"]["questions"] == ["Which subject?"]
    assert client.post(f"/conversations/{id}/retry", json={"user_id": user}).status_code == 409

def test_invalid_proposal_never_creates_record(client, monkeypatch):
    user = make_record(client, "users")["id"]
    mock_reply(monkeypatch, lambda *a, **kw: {"status": "proposed",
        "attempts": [], "proposal": {"answer": "Review", "intent": "task", "modules": [],
        "fields": [], "questions": [], "proposals": [{"kind": "task", "title": "Invalid",
        "payload": {"title": "Invalid", "duration_minutes": -5}}]}})
    id = client.post("/conversations", json={"user_id": user}).json()["id"]
    action = client.post(f"/conversations/{id}/messages", json={"user_id": user, "text": "Task"}).json()["messages"][-1]["actions"][0]
    assert client.post(f"/conversations/{id}/actions/{action['id']}/preview",
        json={"user_id": user, "payload": action["payload"]}).status_code == 422
    assert client.get(f"/records/planning_tasks?user_id={user}").json() == []

def test_multiple_modules_activate_only_after_review(client, monkeypatch):
    from test_planning import academic_setup, study
    from test_schedule import sample
    user, topic = academic_setup(client)
    equipment = client.post("/records/equipment", json={"user_id": user, "name": "Mat"}).json()
    exercise = client.post("/records/exercises", json={"user_id": user, "name": "Row",
        "equipment_id": equipment["id"]}).json()["id"]
    fitness = {"limits": {"days": ["2027-01-04"], "allowed_exercise_ids": [exercise],
        "max_minutes": 30, "goals": "Strength", "restrictions_reviewed": True},
        "proposal": {"explanation": "Start gradually", "days": [{"day": "2027-01-04",
        "explanation": "Training day", "exercises": [{"exercise_id": exercise, "sets": 2,
        "reps": 8, "target_rpe": 6, "explanation": "Start easy"}]}]}}
    proposals = [
        {"kind": "academic", "title": "Study", "payload": {"limits": {"minutes_by_day": {"2027-01-02": 40}},
         "proposal": study(topic)}},
        {"kind": "fitness", "title": "Training", "payload": fitness},
        {"kind": "schedule", "title": "Week", "payload": sample(user)}]
    mock_reply(monkeypatch, lambda *a, **kw: {
        "status": "proposed", "attempts": [], "proposal": {"answer": "Review these plans",
        "intent": "plan", "modules": ["academic", "fitness", "schedule"], "fields": [],
        "questions": [], "proposals": proposals}})
    id = client.post("/conversations", json={"user_id": user}).json()["id"]
    actions = client.post(f"/conversations/{id}/messages", json={"user_id": user, "text": "Plan my week"}).json()["messages"][-1]["actions"]
    assert client.get("/planning/versions", params={"user_id": user}).json() == []
    assert client.get("/schedules/active", params={"user_id": user}).json() is None
    for action in actions:
        base = f"/conversations/{id}/actions/{action['id']}"
        preview = client.post(base + "/preview", json={"user_id": user, "payload": action["payload"]})
        assert preview.status_code == 200, preview.text
        if action["kind"] == "fitness":
            assert client.post(base + "/approve", json={"user_id": user, "confirmed": True}).status_code == 409
        approved = client.post(base + "/approve", json={"user_id": user, "confirmed": True, "reviewed_exercises": True})
        assert approved.status_code == 200, approved.text
    assert client.get("/planning/active/academic", params={"user_id": user}).json()
    assert client.get("/planning/active/fitness", params={"user_id": user}).json()
    assert client.get("/schedules/active", params={"user_id": user}).json()

def test_task_update_preserves_record_until_approval(client, monkeypatch):
    user = make_record(client, "users")["id"]
    task = client.post("/records/planning_tasks", json={"user_id": user, "title": "Read",
        "duration_minutes": 30, "status": "open"}).json()
    mock_reply(monkeypatch, lambda *a, **kw: {
        "status": "proposed", "attempts": [], "proposal": {"answer": "Review the change",
        "intent": "update", "modules": ["personal"], "fields": [], "questions": [],
        "proposals": [{"kind": "task", "title": "Extend reading", "payload": {
            "task_id": task["id"], "resource": "planning_tasks", "duration_minutes": 45}}]}})
    id = client.post("/conversations", json={"user_id": user}).json()["id"]
    action = client.post(f"/conversations/{id}/messages", json={"user_id": user, "text": "Extend reading"}).json()["messages"][-1]["actions"][0]
    base = f"/conversations/{id}/actions/{action['id']}"
    assert client.post(base + "/preview", json={"user_id": user, "payload": action["payload"]}).status_code == 200
    assert client.get(f"/records/planning_tasks/{task['id']}").json()["duration_minutes"] == 30
    assert client.post(base + "/approve", json={"user_id": user, "confirmed": True}).status_code == 200
    assert client.get(f"/records/planning_tasks/{task['id']}").json()["duration_minutes"] == 45

def test_prerequisite_records_require_approval(client, monkeypatch):
    user = make_record(client, "users")["id"]
    mock_reply(monkeypatch, lambda *a, **kw: {
        "status": "proposed", "attempts": [], "proposal": {"answer": "Add the subject first",
        "intent": "study", "modules": ["academic"], "fields": [], "questions": [],
        "proposals": [{"kind": "record", "title": "Math", "payload": {
            "resource": "subjects", "fields": {"name": "Math", "term": "Spring"}}}]}})
    id = client.post("/conversations", json={"user_id": user}).json()["id"]
    action = client.post(f"/conversations/{id}/messages", json={"user_id": user, "text": "Plan Math study"}).json()["messages"][-1]["actions"][0]
    base = f"/conversations/{id}/actions/{action['id']}"
    assert client.post(base + "/preview", json={"user_id": user, "payload": action["payload"]}).status_code == 200
    assert client.get("/records/subjects", params={"user_id": user}).json() == []
    assert client.post(base + "/approve", json={"user_id": user, "confirmed": True}).status_code == 200
    assert len(client.get("/records/subjects", params={"user_id": user}).json()) == 1
