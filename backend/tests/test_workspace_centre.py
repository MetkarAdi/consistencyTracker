from test_records import client, make_record


def add(client, user, kind, fields):
    return client.post("/workspace/quick-add", json={"user_id": user, "kind": kind, "fields": fields})


def activity(client, user):
    return client.get("/workspace/activity", params={"user_id": user}).json()


def test_quick_add_search_and_safe_undo(client):
    user = make_record(client, "users")["id"]
    other = make_record(client, "users")["id"]
    response = add(client, user, "task", {"title": "Read chapter", "duration_minutes": 25, "status": "open"})
    assert response.status_code == 201, response.text
    task = response.json()["id"]
    assert add(client, user, "task", {"title": "Invalid", "duration_minutes": -1, "status": "open"}).status_code == 422
    assert add(client, user, "note", {"title": "Reading notes", "body": "Chapter summary"}).status_code == 201
    results = client.get("/workspace/search", params={"user_id": user, "q": "chapter"}).json()
    assert {r["kind"] for r in results} >= {"task", "note"}
    assert client.get("/workspace/search", params={"user_id": other, "q": "chapter"}).json() == []
    audit = next(c for c in activity(client, user)["changes"] if c["resource"] == "planning_tasks")
    assert audit["reversible"] and audit["actor"] == "user"
    path = f"/workspace/activity/{audit['id']}/revert"
    assert client.post(path, json={"user_id": other, "confirmed": True}).status_code == 404
    assert client.post(path, json={"user_id": user}).status_code == 409
    assert client.post(path, json={"user_id": user, "confirmed": True}).status_code == 200
    assert client.get(f"/records/planning_tasks/{task}").json()["archived_at"]
    assert client.post(path, json={"user_id": user, "confirmed": True}).status_code == 409


def test_undo_update_and_protect_later_edits_and_dependencies(client):
    user = make_record(client, "users")["id"]
    task = add(client, user, "task", {"title": "Original", "duration_minutes": 20, "status": "open"}).json()["id"]
    path = f"/records/planning_tasks/{task}"
    assert client.patch(path, json={"title": "Edited"}).status_code == 200
    update = activity(client, user)["changes"][0]
    assert update["before"]["title"] == "Original"
    assert client.post(f"/workspace/activity/{update['id']}/revert", json={"user_id": user, "confirmed": True}).status_code == 200
    assert client.get(path).json()["title"] == "Original"
    creation = next(c for c in activity(client, user)["changes"] if c["action"] == "create")
    assert client.post(f"/workspace/activity/{creation['id']}/revert", json={"user_id": user, "confirmed": True}).status_code == 409
    second = add(client, user, "task", {"title": "Linked", "duration_minutes": 20, "status": "open"}).json()["id"]
    plan = make_record(client, "plan_versions", user)["id"]
    assert client.post("/records/schedule_blocks", json={"user_id": user, "plan_version_id": plan,
        "task_id": second, "starts_at": "2027-01-01T10:00:00Z", "ends_at": "2027-01-01T11:00:00Z"}).status_code == 201
    creation = next(c for c in activity(client, user)["changes"] if c["resource"] == "planning_tasks"
                    and c["record_id"] == str(second))
    assert client.post(f"/workspace/activity/{creation['id']}/revert", json={"user_id": user, "confirmed": True}).status_code == 409


def test_goal_requires_approval_and_layout_is_versioned(client):
    user = make_record(client, "users")["id"]
    response = add(client, user, "goal", {"objective": "Learn piano", "areas": ["personal"]})
    assert response.status_code == 201 and response.json()["pending"]
    assert client.get("/personal-context", params={"user_id": user}).json()["goals"] == []
    layout = client.get("/workspace/dashboard-layout", params={"user_id": user}).json()
    layout["widgets"].reverse()
    layout["widgets"][0]["visible"] = False
    body = {"user_id": user, **layout}
    saved = client.put("/workspace/dashboard-layout", json=body)
    assert saved.status_code == 200 and saved.json()["revision"] == 1
    assert client.put("/workspace/dashboard-layout", json=body).status_code == 409
    assert client.put("/workspace/dashboard-layout", json={**body, "revision": 1, "widgets": []}).status_code == 422


def test_notification_preferences_do_not_approve_or_reject(client):
    user = make_record(client, "users")["id"]
    add(client, user, "goal", {"objective": "Read daily"})
    notices = client.get("/workspace/notifications", params={"user_id": user}).json()
    key = notices[0]["key"]
    for state in ("snoozed", "dismissed", "unread"):
        response = client.post("/workspace/notifications", json={"user_id": user, "key": key, "state": state})
        assert response.status_code == 200
        assert client.get("/workspace/notifications", params={"user_id": user}).json()[0]["state"] == state
    assert len(activity(client, user)["pending"]) == 1
    assert client.post("/workspace/notifications", json={"user_id": user, "key": "missing", "state": "read"}).status_code == 404


def test_note_edits_are_reversible(client):
    user = make_record(client, "users")["id"]
    id = add(client, user, "note", {"title": "Draft", "body": "First"}).json()["id"]
    assert client.put(f"/workspace/notes/{id}", json={"user_id": user, "title": "Draft", "body": "Second"}).status_code == 200
    audit = activity(client, user)["changes"][0]
    assert client.post(f"/workspace/activity/{audit['id']}/revert", json={"user_id": user, "confirmed": True}).status_code == 200
    assert client.get("/workspace/notes", params={"user_id": user}).json()[0]["body"] == "First"


def test_quick_add_preserves_local_time_on_sqlite(client):
    user = make_record(client, "users")["id"]
    response = client.post("/workspace/quick-add", json={"user_id": user, "kind": "commitment",
        "timezone_name": "America/New_York", "fields": {"title": "Meeting",
            "starts_at": "2027-01-04T15:00:00Z", "ends_at": "2027-01-04T16:00:00Z"}})
    assert response.status_code == 201, response.text
    row = client.get("/records/commitments/" + str(response.json()["id"])).json()
    assert row["starts_at"].startswith("2027-01-04T10:00")
    assert row["ends_at"].startswith("2027-01-04T11:00")
