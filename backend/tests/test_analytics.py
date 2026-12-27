from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from unittest.mock import patch
from test_records import client, make_record
from app.analytics_metrics import bounds
from app.crud import session
from app.main import app
from app.analytics_metrics import calculate
from test_schedule import sample


def test_bounds():
    assert bounds(date(2026, 12, 31), "month") == (date(2026, 12, 1), date(2027, 1, 1))
    assert bounds(date(2027, 1, 3), "week") == (date(2026, 12, 28), date(2027, 1, 4))


def test_metrics_from_records_and_schedule(client):
    user = make_record(client, "users")["id"]
    subject = client.post("/records/subjects", json={"user_id": user, "name": "Math", "term": "1"}).json()
    topic = client.post("/records/topics", json={"user_id": user, "subject_id": subject["id"], "name": "Matrices"}).json()
    for mode, minutes in (("learning", 30), ("practice", 20), ("revision", 10)):
        assert client.post("/planning/events/academic", json={"user_id": user, "topic_id": topic["id"],
            "day": "2027-01-04", "mode": mode, "minutes": minutes, "status": "complete"}).status_code == 201
    equipment = client.post("/records/equipment", json={"user_id": user, "name": "Dumbbell"}).json()
    exercise = client.post("/records/exercises", json={"user_id": user, "name": "Row", "equipment_id": equipment["id"]}).json()
    for d, load in (("2027-01-04", 10), ("2027-01-05", 12)):
        assert client.post("/planning/events/fitness", json={"user_id": user, "day": d, "attended": True,
            "sets": [{"exercise_id": exercise["id"], "set_number": 1, "reps": 8, "load_kg": load}]}).status_code == 201
    v = client.post("/schedules/generate", json=sample(user)).json()
    client.post(f"/schedules/versions/{v['id']}/approve", json={"user_id": user, "confirmed": True})
    client.post("/schedules/actuals", json={"user_id": user, "version_id": v["id"], "item_id": "study",
        "actual_minutes": 60, "complete": True})
    # Fixed clock makes missed and pending states reproducible.
    override = app.dependency_overrides[session]
    dbgen = override()
    db = next(dbgen)
    try:
        m = calculate(db, user, date(2027,1,4), date(2027,1,11), ZoneInfo("UTC"), datetime(2027,1,7))
    finally:
        dbgen.close()
    assert m["study"]["minutes"] == 60
    assert m["study"]["topics_touched"] == 1
    assert m["study"]["practice_sessions"] == 1
    assert m["fitness"]["volume_kg"] == 176
    assert m["fitness"]["progression"][0]["change_kg"] == 2
    assert m["schedule"]["completed"] == 1
    assert m["schedule"]["missed"] == 2
    assert m["consistency"]["active_days"] == 2


def test_review_ai_cannot_invent_metrics_or_actions(client):
    user = make_record(client, "users")["id"]
    subject = client.post("/records/subjects", json={"user_id": user, "name": "Math", "term": "1"}).json()
    topic = client.post("/records/topics", json={"user_id": user, "subject_id": subject["id"], "name": "A"}).json()
    today = date.today()
    client.post("/planning/events/academic", json={"user_id": user, "topic_id": topic["id"],
        "day": str(today), "mode": "learning", "minutes": 30, "status": "in_progress"})
    with patch("app.analytics_routes.generate", return_value={"status": "proposed",
        "proposal": {"suggestion_ids": ["invented"]}, "attempts": []}):
        r = client.post("/analytics/reviews", json={"user_id": user, "week": str(today), "timezone": "UTC"})
    assert r.status_code == 201, r.text
    review = r.json()
    assert review["metrics"]["study"]["minutes"] == 30
    assert review["provider"] is None
    assert {"practice", "revision"} <= {s["id"] for s in review["suggestions"]}
    assert client.post(f"/analytics/reviews/{review['id']}/approve", json={"user_id": user}).status_code == 409
    assert client.post(f"/analytics/reviews/{review['id']}/edit", json={"user_id": user, "suggestion_ids": ["invented"]}).status_code == 422
    assert client.post(f"/analytics/reviews/{review['id']}/edit", json={"user_id": user, "suggestion_ids": ["practice"]}).status_code == 200
    assert client.post(f"/analytics/reviews/{review['id']}/approve", json={"user_id": user, "confirmed": True}).json()["state"] == "approved"
    assert client.post(f"/analytics/reviews/{review['id']}/edit", json={"user_id": user, "suggestion_ids": ["revision"]}).status_code == 409


def test_dashboard_and_period_endpoints(client):
    user = make_record(client, "users")["id"]
    assert client.get("/analytics/dashboard", params={"user_id": user}).status_code == 200
    for period in ("week", "month"):
        q = {"user_id": user, "anchor": "2027-01-05", "period": period}
        assert client.get("/analytics/metrics", params=q).status_code == 200
        assert len(client.get("/analytics/trend", params=q).json()) == 6
    assert client.get("/analytics/metrics", params={"user_id": user, "anchor": "bad"}).status_code == 422
