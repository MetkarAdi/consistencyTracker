from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import sessionmaker
from sqlalchemy import select
from test_records import client, make_record
from app.crud import session
from app.main import app
from app.models import Automation, AutomationNotice, AutomationRun, MODELS, PersonalGoal, PlanningEvent
from app.automation import AutomationConfig, next_time
from app.automation_worker import claim, process, tick

UTC = timezone.utc

def factory():
    generator = app.dependency_overrides[session]()
    db = next(generator)
    result = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    generator.close()
    return result

def create(client, user, permission="execute", kind="monitor", **config):
    r = client.post("/automations", json={"user_id": user, "name": kind, "kind": kind,
        "permission": permission, "enabled": True, "config": config})
    assert r.status_code == 201, r.text
    return r.json()

def test_schedule_timezone_and_dst():
    config = AutomationConfig(timezone="America/New_York", hour=2, minute=30)
    # The missing 02:30 local time advances to the first valid minute.
    assert next_time("morning", config, datetime(2026, 3, 8, 5, tzinfo=UTC)) == datetime(2026, 3, 8, 7, tzinfo=UTC)
    weekly = AutomationConfig(timezone="UTC", weekday=0, hour=8)
    assert next_time("weekly", weekly, datetime(2026, 3, 9, 8, tzinfo=UTC)) == datetime(2026, 3, 16, 8, tzinfo=UTC)

def test_monitor_worker_dedup_and_approved_execution(client):
    user = make_record(client, "users")["id"]
    f = factory()
    now = datetime.now(UTC)
    with f.begin() as db:
        db.add(MODELS["commitments"](user_id=user, title="Meeting A", starts_at=now+timedelta(hours=1), ends_at=now+timedelta(hours=3)))
        db.add(MODELS["commitments"](user_id=user, title="Meeting B", starts_at=now+timedelta(hours=2), ends_at=now+timedelta(hours=4)))
    job = create(client, user, checks=["conflicts"])
    item = claim(f, datetime.now(UTC))
    assert item and claim(f, datetime.now(UTC)) is None
    process(f, *item, datetime.now(UTC))
    notices = client.get("/automations/notices", params={"user_id": user}).json()
    conflict = next(n for n in notices if n["title"] == "Schedule conflict")
    assert conflict["evidence"]["entries"] == ["Meeting A", "Meeting B"]
    assert client.get("/records/planning_tasks", params={"user_id": user}).json() == []
    assert client.post(f"/automations/{job['id']}/run", json={"user_id": user, "confirmed": True}).status_code == 200
    assert tick(f)
    assert len(client.get("/automations/notices", params={"user_id": user}).json()) == len(notices)
    path = f"/automations/notices/{conflict['id']}/approve"
    assert client.post(path, json={"user_id": user}).status_code == 409
    assert client.post(path, json={"user_id": user, "confirmed": True, "title": "Review meetings"}).status_code == 200
    assert client.post(path, json={"user_id": user, "confirmed": True}).status_code == 409
    tasks = client.get("/records/planning_tasks", params={"user_id": user}).json()
    assert len(tasks) == 1 and tasks[0]["title"] == "Review meetings"
    runs = client.get(f"/automations/{job['id']}/runs", params={"user_id": user}).json()
    assert len(runs) == 2

def test_pause_permissions_and_revision(client):
    user = make_record(client, "users")["id"]
    job = create(client, user, permission="observe", checks=["deadlines"])
    f = factory()
    with f.begin() as db:
        db.add(MODELS["commitments"](user_id=user, title="Class", starts_at=datetime.now(UTC)+timedelta(hours=2),
                                     ends_at=datetime.now(UTC)+timedelta(hours=3)))
    assert tick(f)
    notice = client.get("/automations/notices", params={"user_id": user}).json()[0]
    assert notice["recommendation"] is None and notice["proposal"] is None
    body = {"user_id": user, "revision": job["revision"], "name": job["name"], "permission": "execute",
            "enabled": False, "config": job["config"]}
    assert client.put(f"/automations/{job['id']}", json=body).status_code == 200
    assert client.put(f"/automations/{job['id']}", json=body).status_code == 409
    assert client.post(f"/automations/{job['id']}/run", json={"user_id": user, "confirmed": True}).status_code == 409
    assert client.post(f"/automations/notices/{notice['id']}/approve", json={"user_id": user, "confirmed": True}).status_code == 409

def test_weekly_and_stalled_goal_observations(client):
    user = make_record(client, "users")["id"]
    f = factory()
    with f.begin() as db:
        db.add(PersonalGoal(user_id=user, objective="Study", reason="", areas=["academic"], priority=3,
            status="active", progress_mode="manual", target_value=100, unit="sessions", manual_progress=20,
            milestones=[], links=[], fingerprint="a"*64, revision=1))
    monitor = create(client, user, permission="recommend", checks=["goals"], stall_days=1)
    assert tick(f)
    with f.begin() as db:
        row = db.get(Automation, monitor["id"])
        # Assign a new JSON value to persist nested changes.
        row.state = {"goals": {k: {**v, "since": "2000-01-01"} for k,v in row.state["goals"].items()}}
    client.post(f"/automations/{monitor['id']}/run", json={"user_id": user, "confirmed": True})
    assert tick(f)
    assert any(n["title"] == "Goal progress has stalled" for n in client.get("/automations/notices", params={"user_id": user}).json())
    weekly = create(client, user, kind="weekly")
    client.post(f"/automations/{weekly['id']}/run", json={"user_id": user, "confirmed": True})
    assert tick(f)
    assert any(n["title"] == "Weekly progress review" for n in client.get("/automations/notices", params={"user_id": user}).json())

def test_subject_workout_workload_and_briefing(client):
    user = make_record(client, "users")["id"]
    subject = make_record(client, "subjects", user)
    f = factory()
    with f.begin() as db:
        db.get(MODELS["subjects"], subject["id"]).created_at = datetime.now(UTC)-timedelta(days=20)
        db.add(PlanningEvent(user_id=user, kind="fitness", payload={
            "day": str(datetime.now(UTC).date()), "attended": False, "sets": []}))
        db.add(MODELS["planning_tasks"](user_id=user, title="Large task", duration_minutes=500, status="open"))
    create(client, user, permission="recommend", checks=["subjects", "workouts", "workload"])
    assert tick(f)
    titles = {n["title"] for n in client.get("/automations/notices", params={"user_id": user}).json()}
    assert {"Subject may need attention", "Workout marked missed", "Large open task backlog"} <= titles
    for kind, title in [("morning", "Morning briefing"), ("evening", "Evening check-in")]:
        job = create(client, user, permission="observe", kind=kind)
        client.post(f"/automations/{job['id']}/run", json={"user_id": user, "confirmed": True})
        assert tick(f)
        assert title in {n["title"] for n in client.get("/automations/notices", params={"user_id": user}).json()}

def test_failed_job_retries_without_partial_notifications(client, monkeypatch):
    from app import automation_worker
    user = make_record(client, "users")["id"]
    job = create(client, user)
    f = factory()
    def fail(*args):
        raise RuntimeError("test failure")
    monkeypatch.setattr(automation_worker, "detect", fail)
    assert tick(f)
    with f() as db:
        row = db.get(Automation, job["id"])
        assert row.failures == 1 and row.last_error and row.lease_token is None
        assert not list(db.scalars(select(AutomationRun)))
        assert not list(db.scalars(select(AutomationNotice)))
    assert not tick(f)
