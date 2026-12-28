from datetime import date, datetime, timedelta, timezone
from test_records import client, make_record
from test_automation import factory
from app.models import MODELS, PlanningEvent, SyncEntity
from app.progression import streak, level
from app import progression_routes

def settings(client, user, enabled, zone="UTC"):
    return client.put("/progression/settings", json={"user_id": user, "enabled": enabled, "timezone": zone})

def refresh(client, user):
    r = client.post("/progression/refresh", json={"user_id": user})
    assert r.status_code == 200, r.text
    return r.json()

def test_opt_in_dedup_and_corrections(client):
    user = make_record(client, "users")["id"]
    assert refresh(client, user) == {"enabled": False}
    today = datetime.now(timezone.utc).date()
    f = factory()
    with f.begin() as db:
        db.add(PlanningEvent(user_id=user, kind="academic", payload={"day": str(today), "minutes": 45}))
        db.add(SyncEntity(user_id=user, id="a", kind="activity", revision=1,
            payload={"day": str(today), "area": "university", "minutes": 45}))
        db.add(PlanningEvent(user_id=user, kind="fitness", payload={"day": str(today), "attended": True, "sets": []}))
    assert settings(client, user, True).status_code == 200
    data = refresh(client, user)
    assert data["overall"]["xp"] == 60
    assert data["areas"]["academic"]["xp"] == 30
    assert refresh(client, user)["overall"]["xp"] == 60
    with f.begin() as db:
        row = db.get(SyncEntity, (user, "a"))
        row.payload = {**row.payload, "minutes": 10}
        event = db.query(PlanningEvent).filter_by(user_id=user, kind="academic").one()
        event.payload = {**event.payload, "minutes": 10}
    assert refresh(client, user)["areas"]["academic"]["xp"] == 0
    assert settings(client, user, False).status_code == 200
    assert refresh(client, user) == {"enabled": False}
    assert settings(client, user, True, "Asia/Kolkata").status_code == 409

def test_streak_recovery_and_levels():
    start = date(2026, 1, 1)
    days = [start, start+timedelta(days=1), start+timedelta(days=3)]
    assert streak(days, start+timedelta(days=4))["current"] == 3
    assert streak(days, start+timedelta(days=5))["current"] == 0
    days.append(start+timedelta(days=5))
    assert streak(days, days[-1])["current"] == 1
    assert streak(days, days[-1])["best"] == 3
    assert level(99)["level"] == 1 and level(100)["level"] == 2
    assert level(300)["level"] == 3

def test_challenges_require_acceptance_and_award_once(client, monkeypatch):
    user = make_record(client, "users")["id"]
    settings(client, user, True)
    monkeypatch.setattr(progression_routes, "generate", lambda *a, **kw: {"status": "failed", "attempts": []})
    r = client.post("/progression/challenges/generate", json={"user_id": user})
    assert r.status_code == 200 and r.json()["provider"] == "rule-based"
    assert client.post("/progression/challenges/generate", json={"user_id": user}).status_code == 409
    assert client.post("/progression/challenges/accept", json={"user_id": user, "area": "academic"}).status_code == 409
    target = next(c["target"] for c in r.json()["challenges"] if c["area"] == "academic")
    assert client.post("/progression/challenges/accept", json={"user_id": user, "area": "academic", "confirmed": True}).status_code == 200
    f = factory()
    with f.begin() as db:
        db.add(PlanningEvent(user_id=user, kind="academic", payload={
            "day": str(datetime.now(timezone.utc).date()), "minutes": target}))
    data = refresh(client, user)
    challenge = next(c for c in data["weekly"]["challenges"] if c["area"] == "academic")
    assert challenge["complete"]
    xp = data["overall"]["xp"]
    assert xp >= 40 and refresh(client, user)["overall"]["xp"] == xp

def test_office_task_completion_and_goal_milestones(client):
    from test_personal_context import propose, decide
    user = make_record(client, "users")["id"]
    settings(client, user, True)
    task = make_record(client, "office_tasks", user)
    assert client.patch(f"/records/office_tasks/{task['id']}", json={"status": "done"}).status_code == 200
    goal = propose(client, user, "goal", {"objective": "Learn concepts", "areas": ["academic"],
        "milestones": [{"title": "Review", "complete": True}]}).json()
    assert decide(client, user, goal["id"], confirmed=True).status_code == 200
    data = refresh(client, user)
    assert data["areas"]["office"]["xp"] == 20
    assert data["areas"]["academic"]["xp"] == 15
    assert refresh(client, user)["overall"]["xp"] == 35

def test_ai_challenges_use_validated_provider_output(client, monkeypatch):
    import json
    from app.ai import generate
    user = make_record(client, "users")["id"]
    settings(client, user, True)
    def transport(model, prompt, schema):
        assert "previous_week" in prompt
        return json.dumps({"challenges": [
            {"area": a, "title": a, "description": "Track consistent practice", "target": t}
            for a,t in [("academic", 20), ("fitness", 1), ("office", 20)]]}), {}
    def simulated(*args, **kwargs):
        return generate(*args, **kwargs, transport=transport, available={"groq"})
    monkeypatch.setattr(progression_routes, "generate", simulated)
    r = client.post("/progression/challenges/generate", json={"user_id": user})
    assert r.status_code == 200 and r.json()["provider"] == "groq"
    assert refresh(client, user)["weekly"]["provider"] == "groq"
