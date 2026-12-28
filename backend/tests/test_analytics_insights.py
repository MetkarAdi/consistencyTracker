from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from test_records import client, make_record
from test_schedule import sample
from app.analytics_detail import detail, totals, buckets
from app.analytics_report import report_data, selected_report
from app.crud import session
from app.main import app
from app import analytics_routes

def test_insights_uses_recorded_subjects_training_and_comparison(client):
    user = make_record(client, "users")["id"]
    today = datetime.now(timezone.utc).date()
    subject = client.post("/records/subjects", json={"user_id": user, "name": "Math", "term": "1"}).json()
    topic = client.post("/records/topics", json={"user_id": user, "subject_id": subject["id"], "name": "Matrices"}).json()
    for day, minutes in [(today, 40), (today-timedelta(days=8), 20)]:
        r = client.post("/planning/events/academic", json={"user_id": user, "topic_id": topic["id"],
            "day": str(day), "mode": "revision", "minutes": minutes, "status": "complete"})
        assert r.status_code == 201
    equipment = client.post("/records/equipment", json={"user_id": user, "name": "Weights"}).json()
    exercise = client.post("/records/exercises", json={"user_id": user, "name": "Row", "equipment_id": equipment["id"]}).json()
    for offset, load in [(1, 10), (0, 12)]:
        assert client.post("/planning/events/fitness", json={"user_id": user, "day": str(today-timedelta(days=offset)),
            "attended": True, "sets": [{"exercise_id": exercise["id"], "set_number": 1, "reps": 5, "load_kg": load}]}).status_code == 201
    q = {"user_id": user, "start": str(today-timedelta(days=6)), "end": str(today), "group": "day"}
    r = client.get("/analytics/insights", params=q)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["totals"]["study_minutes"] == 40 and data["previous"]["study_minutes"] == 20
    assert data["totals"]["volume_kg"] == 110 and data["totals"]["workouts"] == 2
    assert data["subjects"][0]["topics"][0]["status"] == "complete"
    assert [p["kg"] for p in data["strength"]] == [10, 12]
    for group in ["week", "month"]:
        result = client.get("/analytics/insights", params={**q, "group": group}).json()
        assert sum(b["study_minutes"] for b in result["buckets"]) == 40
    assert client.get("/analytics/insights", params={**q, "start": str(today+timedelta(days=1))}).status_code == 422
    assert client.get("/analytics/insights", params={**q, "start": "2000-01-01"}).status_code == 422

def test_schedule_actuals_and_postponements_are_versioned(client):
    user = make_record(client, "users")["id"]
    v = client.post("/schedules/generate", json=sample(user)).json()
    assert client.post(f"/schedules/versions/{v['id']}/approve", json={"user_id": user, "confirmed": True}).status_code == 200
    client.post("/schedules/actuals", json={"user_id": user, "version_id": v["id"], "item_id": "study",
        "actual_minutes": 45, "complete": True})
    gen = app.dependency_overrides[session]()
    db = next(gen)
    try:
        data = detail(db, user, date(2027, 1, 4), date(2027, 1, 7), ZoneInfo("UTC"), datetime(2027, 1, 7))
        result = totals(data["days"], date(2027, 1, 7))
        assert result["actual_minutes"] == 45 and result["actual_blocks_logged"] == 1
        assert result["planned_minutes"] >= 180 and result["unlogged"] > 0
        assert sum(b["planned_minutes"] for b in buckets(data["days"], "month", date(2027, 1, 7))) == result["planned_minutes"]
    finally:
        gen.close()

def test_report_rejects_invented_ai_and_saves_evidence(client, monkeypatch):
    user = make_record(client, "users")["id"]
    monkeypatch.setattr(analytics_routes, "generate", lambda *a, **kw: {"status": "failed", "attempts": []})
    r = client.post("/analytics/reports", json={"user_id": user, "week": str(date.today()), "timezone": "UTC"})
    assert r.status_code == 201, r.text
    report = r.json()["metrics"]["report"]
    assert report["findings"] and report["suggestions"]
    try:
        selected_report(report, ["invented"], [report["suggestions"][0]["id"]])
        assert False
    except ValueError:
        pass
    assert client.post("/analytics/reports", json={"user_id": user, "week": str(date.today()+timedelta(days=14))}).status_code == 422

def test_deferred_task_transitions_count_once(client):
    user = make_record(client, "users")["id"]
    task = make_record(client, "planning_tasks", user)
    client.patch(f"/records/planning_tasks/{task['id']}", json={"status": "deferred"})
    client.patch(f"/records/planning_tasks/{task['id']}", json={"title": "Updated title"})
    today = datetime.now(timezone.utc).date()
    data = client.get("/analytics/insights", params={"user_id": user, "start": str(today), "end": str(today)}).json()
    assert data["totals"]["postponed"] == 1
    assert data["postponements"][0]["kind"] == "status"

def test_ai_report_selection_is_validated(client, monkeypatch):
    import json
    from app.ai import generate
    user = make_record(client, "users")["id"]
    def transport(model, prompt, schema):
        return json.dumps({"finding_ids": ["no_logs"], "suggestion_ids": ["review"]}), {}
    def simulated(*args, **kwargs):
        return generate(*args, **kwargs, transport=transport, available={"groq"})
    monkeypatch.setattr(analytics_routes, "generate", simulated)
    r = client.post("/analytics/reports", json={"user_id": user, "week": str(datetime.now(timezone.utc).date())})
    assert r.status_code == 201 and r.json()["provider"] == "groq"
    assert r.json()["metrics"]["report"]["findings"][0]["id"] == "no_logs"
    def invalid(model, prompt, schema):
        return json.dumps({"finding_ids": ["invented"], "suggestion_ids": ["review"]}), {}
    monkeypatch.setattr(analytics_routes, "generate", lambda *a, **kw: generate(*a, **kw, transport=invalid, available={"groq"}))
    r = client.post("/analytics/reports", json={"user_id": user, "week": str(datetime.now(timezone.utc).date())})
    assert r.status_code == 201 and r.json()["provider"] is None
