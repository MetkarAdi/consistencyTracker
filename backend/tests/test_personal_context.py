from test_records import client, make_record
from test_conversations import mock_reply


def propose(client, user, kind, values, operation="create", record_id=None, revision=None):
    return client.post("/personal-context/changes", json={"user_id": user, "change": {
        "kind": kind, "operation": operation, "values": values,
        "record_id": record_id, "base_revision": revision}})


def decide(client, user, id, **flags):
    return client.post(f"/personal-context/changes/{id}/approve", json={"user_id": user, **flags})


def context(client, user):
    return client.get("/personal-context", params={"user_id": user}).json()


def test_fact_approval_deduplication_and_revision(client):
    user = make_record(client, "users")["id"]
    values = {"category": "preference", "content": "Study in the morning",
              "certainty": "confirmed", "areas": ["academic"]}
    change = propose(client, user, "fact", values).json()
    assert context(client, user)["facts"] == []
    assert propose(client, user, "fact", {**values, "content": " study  IN the morning "}).status_code == 409
    assert decide(client, user, change["id"], confirmed=True).status_code == 409
    assert decide(client, user, change["id"], confirmed=True, reviewed_fact=True).status_code == 200
    fact = context(client, user)["facts"][0]
    assert fact["revision"] == 1 and fact["certainty"] == "confirmed"
    assert decide(client, user, change["id"], confirmed=True, reviewed_fact=True).status_code == 409
    update = propose(client, user, "fact", {"content": "Study in the evening", "certainty": "inferred"},
                     "update", fact["id"], fact["revision"]).json()
    assert decide(client, user, update["id"], confirmed=True).status_code == 200
    assert context(client, user)["facts"][0]["certainty"] == "inferred"
    assert propose(client, user, "fact", {"content": "Stale"}, "update", fact["id"], 1).status_code == 409
    archive = propose(client, user, "fact", {}, "archive", fact["id"], 2).json()
    assert decide(client, user, archive["id"], confirmed=True).status_code == 200
    assert context(client, user)["facts"][0]["archived_at"]


def test_goal_lifecycle_and_cross_module_links(client):
    user = make_record(client, "users")["id"]
    task = make_record(client, "office_tasks", user)
    study = make_record(client, "study_sessions", user)
    workout = make_record(client, "workouts", user)
    links = [{"resource": "office_tasks", "record_id": str(task["id"])},
             {"resource": "study_sessions", "record_id": str(study["id"])},
             {"resource": "workouts", "record_id": str(workout["id"])}]
    values = {"objective": "Build consistency", "reason": "Develop skills",
              "areas": ["office", "academic", "fitness"], "deadline": "2027-05-01",
              "progress_mode": "milestones", "milestones": [
                  {"title": "First", "complete": True}, {"title": "Second", "complete": False}],
              "links": links}
    change = propose(client, user, "goal", values).json()
    assert decide(client, user, change["id"], confirmed=True).status_code == 200
    goal = context(client, user)["goals"][0]
    assert goal["progress"]["percent"] == 50 and len(goal["links"]) == 3
    assert propose(client, user, "goal", {"status": "completed"}, "update", goal["id"], 1).status_code == 422
    update = propose(client, user, "goal", {"status": "completed", "progress_mode": "manual",
                     "manual_progress": 100}, "update", goal["id"], 1).json()
    assert decide(client, user, update["id"], confirmed=True).status_code == 200
    assert context(client, user)["goals"][0]["completed_at"]
    assert propose(client, user, "goal", {"objective": " BUILD consistency "}).status_code == 409
    other = make_record(client, "users")["id"]
    assert propose(client, other, "goal", {"objective": "Other", "links": links}).status_code == 422
    assert client.get("/personal-context/link-options", params={"user_id": user}).status_code == 200


def test_chat_memory_and_fact_confirmation(client, monkeypatch):
    user = make_record(client, "users")["id"]
    mock_reply(monkeypatch, lambda *a, **kw: {"status": "proposed", "attempts": [], "proposal": {
        "answer": "Review this preference", "intent": "save preference", "modules": ["personal"],
        "fields": [{"label": "Time", "value": "Morning"}], "questions": ["Which days?"],
        "proposals": [{"kind": "fact", "title": "Preference", "payload": {
            "operation": "create", "values": {"category": "preference", "content": "Study mornings",
            "certainty": "confirmed", "areas": ["academic"]}}}]}})
    thread = client.post("/conversations", json={"user_id": user}).json()["id"]
    response = client.post(f"/conversations/{thread}/messages", json={"user_id": user, "text": "Remember this"})
    assert response.status_code == 200, response.text
    action = response.json()["messages"][-1]["actions"][0]
    base = f"/conversations/{thread}/actions/{action['id']}"
    preview = client.post(base + "/preview", json={"user_id": user, "payload": action["payload"]})
    assert preview.status_code == 200, preview.text
    assert client.post(base + "/approve", json={"user_id": user, "confirmed": True}).status_code == 409
    assert client.post(base + "/approve", json={"user_id": user, "confirmed": True, "reviewed_fact": True}).status_code == 200
    memories = client.get("/personal-context/memories", params={"user_id": user}).json()
    memory = memories[0]
    assert memory["state"]["turns"][0]["inferences"][0]["certainty"] == "inferred"
    path = f"/personal-context/memories/{thread}?user_id={user}"
    body = {"revision": memory["revision"], "state": {"turns": []}, "confirmed": True}
    assert client.put(path, json={**body, "confirmed": False}).status_code == 409
    assert client.put(path, json=body).status_code == 200
    assert client.put(path, json=body).status_code == 409


def test_linked_progress_tracks_existing_records(client):
    user = make_record(client, "users")["id"]
    study = make_record(client, "study_sessions", user)
    values = {"objective": "Study for an hour", "areas": ["academic"],
              "progress_mode": "linked", "unit": "minutes", "target_value": 60,
              "links": [{"resource": "study_sessions", "record_id": str(study["id"])}]}
    change = propose(client, user, "goal", values).json()
    assert decide(client, user, change["id"], confirmed=True).status_code == 200
    assert context(client, user)["goals"][0]["progress"]["percent"] == 1.7
    assert client.patch(f"/records/study_sessions/{study['id']}", json={"minutes": 30}).status_code == 200
    assert context(client, user)["goals"][0]["progress"]["percent"] == 50
    assert client.delete(f"/records/study_sessions/{study['id']}").status_code == 200
    assert context(client, user)["goals"][0]["progress"]["missing_links"] == 1


def test_ai_cannot_promote_a_fact_without_review(client):
    from app.crud import session
    from app.main import app
    from app.personal_context import ChangeInput, prepare_change
    user = make_record(client, "users")["id"]
    generator = app.dependency_overrides[session]()
    db = next(generator)
    try:
        result, _ = prepare_change(db, user, ChangeInput(kind="fact", operation="create",
            values={"category": "routine", "content": "Run daily", "certainty": "confirmed"}), source="ai")
        assert result["values"]["certainty"] == "inferred"
        assert result["values"]["source"] == "AI proposal"
    finally:
        generator.close()
