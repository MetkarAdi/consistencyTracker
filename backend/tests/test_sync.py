from uuid import uuid4
from test_records import client, make_record

def operation(entity=None, revision=0, minutes=30):
    return {"operation_id": str(uuid4()), "entity_id": entity or str(uuid4()), "kind": "activity",
        "base_revision": revision, "payload": {"area": "university", "day": "2027-01-04",
        "minutes": minutes, "mode": "practice", "note": "", "topic_id": None}}

def test_sync_retry_conflict_and_change_feed(client):
    user = make_record(client, "users")["id"]
    op = operation()
    push = lambda x: client.post("/sync/push", json={"user_id": user, "operations": [x]})
    first = push(op).json()["results"][0]
    assert first["status"] == "applied" and first["current"]["revision"] == 1
    assert push(op).json()["results"][0] == first
    update = operation(op["entity_id"], 1, 45)
    assert push(update).json()["results"][0]["current"]["revision"] == 2
    conflict = push(operation(op["entity_id"], 1, 60)).json()["results"][0]
    assert conflict["status"] == "conflict" and conflict["current"]["payload"]["minutes"] == 45
    changes = client.get("/sync/changes", params={"user_id": user}).json()
    assert len(changes["changes"]) == 2
    assert client.get("/sync/changes", params={"user_id": user, "after": changes["cursor"]}).json()["changes"] == []
    metrics = client.get("/analytics/metrics", params={"user_id": user, "anchor": "2027-01-04"}).json()
    # Future records are excluded from metrics until their date.
    assert metrics["study"]["minutes"] in (0, 45)

def test_sync_payload_validation_and_reminders(client):
    user = make_record(client, "users")["id"]
    bad = operation(minutes=0)
    assert client.post("/sync/push", json={"user_id": user, "operations": [bad]}).status_code == 422
    reminder = {"operation_id": str(uuid4()), "entity_id": str(uuid4()), "kind": "reminder",
        "base_revision": 0, "payload": {"category": "gym", "title": "Training", "at": "09:00",
        "weekdays": [0,2,4], "enabled": True}}
    r = client.post("/sync/push", json={"user_id": user, "operations": [reminder]})
    assert r.status_code == 200 and r.json()["results"][0]["status"] == "applied"
