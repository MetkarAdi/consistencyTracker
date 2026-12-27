from unittest.mock import patch
from test_records import client, make_record
from app.schedule_schemas import ScheduleInput
from app.schedule_solver import solve, validate_placements
from app.schedule_schemas import Placement
import pytest

def sample(user=1):
    return {"user_id": user, "timezone": "UTC",
      "horizon": {"start": "2027-01-04T08:00", "end": "2027-01-06T18:00"},
      "availability": [
        {"start": "2027-01-04T09:00", "end": "2027-01-04T17:00"},
        {"start": "2027-01-05T09:00", "end": "2027-01-05T17:00"}],
      "items": [
        {"id": "meeting", "title": "Meeting", "area": "office", "minutes": 60, "fixed_start": "2027-01-04T10:00"},
        {"id": "study", "title": "Study", "area": "university", "minutes": 60,
         "deadline": "2027-01-04T12:00", "preferred": [{"start": "2027-01-04T11:00", "end": "2027-01-04T12:00"}]},
        {"id": "gym", "title": "Gym", "area": "fitness", "minutes": 60, "recovery_minutes": 30},
        {"id": "sleep", "title": "Rest", "area": "rest", "minutes": 60, "fixed_start": "2027-01-04T13:00"}],
      "daily_flexible_minutes": 120}

def test_solver_constraints_and_conflicts():
    req = ScheduleInput.model_validate(sample())
    result = solve(req)
    assert result["status"] in ("optimal", "feasible")
    starts = {b["id"]: b["start"] for b in result["blocks"]}
    assert starts["meeting"] == "2027-01-04T10:00:00"
    assert starts["study"] == "2027-01-04T11:00:00"
    validate_placements(req, [Placement(id=b["id"], start=b["start"]) for b in result["blocks"]])
    bad = sample()
    bad["items"][3]["fixed_start"] = "2027-01-04T10:30"
    assert solve(ScheduleInput.model_validate(bad))["status"] == "infeasible"
    with pytest.raises(ValueError):
        validate_placements(req, [Placement(id="meeting", start="2027-01-04T09:00")])

def test_schedule_lifecycle_and_replan(client):
    user = make_record(client, "users")["id"]
    response = client.post("/schedules/generate", json=sample(user))
    assert response.status_code == 201, response.text
    v = response.json()
    assert client.get("/schedules/active", params={"user_id": user}).json() is None
    assert client.post(f"/schedules/versions/{v['id']}/approve", json={"user_id": user}).status_code == 409
    assert client.post(f"/schedules/versions/{v['id']}/approve", json={"user_id": user, "confirmed": True}).status_code == 200
    assert client.post("/schedules/actuals", json={"user_id": user, "version_id": v["id"],
        "item_id": "study", "actual_minutes": 60, "complete": True}).status_code == 201
    replan = client.post(f"/schedules/versions/{v['id']}/replan", json={"user_id": user, "from_time": "2027-01-04T12:00"})
    assert replan.status_code == 201, replan.text
    draft = replan.json()
    assert draft["parent_id"] == v["id"]
    assert "study" not in {b["id"] for b in draft["result"]["blocks"]}
    assert client.get("/schedules/active", params={"user_id": user}).json()["id"] == v["id"]
    assert client.post(f"/schedules/versions/{draft['id']}/reject", json={"user_id": user, "confirmed": True}).status_code == 200
    assert client.post(f"/schedules/versions/{draft['id']}/approve", json={"user_id": user, "confirmed": True}).status_code == 409

def test_edit_fixed_permission_and_optional(client):
    user = make_record(client, "users")["id"]
    data = sample(user)
    data["items"].append({"id": "extra", "title": "Extra", "area": "personal", "minutes": 1440, "required": False})
    v = client.post("/schedules/generate", json=data).json()
    assert "extra" in v["result"]["unplanned"]
    assert client.post(f"/schedules/versions/{v['id']}/approve", json={"user_id": user, "confirmed": True}).status_code == 409
    placements = [{"id": b["id"], "start": b["start"]} for b in v["result"]["blocks"]]
    for p in placements:
        if p["id"] == "meeting":
            p["start"] = "2027-01-04T09:00"
    assert client.post(f"/schedules/versions/{v['id']}/edit", json={"user_id": user, "placements": placements}).status_code == 422
    data["movable_fixed_ids"] = ["meeting"]
    moved = client.post("/schedules/generate", json=data).json()
    assert client.post(f"/schedules/versions/{moved['id']}/edit", json={"user_id": user, "placements": placements}).status_code == 201

def test_ai_is_advisory_and_failure_falls_back(client):
    user = make_record(client, "users")["id"]
    data = sample(user); data["ai_advice"] = True
    with patch("app.schedule_routes.generate", return_value={"status": "failed", "proposal": None, "attempts": []}):
        r = client.post("/schedules/generate", json=data)
    assert r.status_code == 201
    assert r.json()["result"]["advice"] is None

def test_import_existing_commitments_and_availability(client):
    user = make_record(client, "users")["id"]
    client.post("/records/availability", json={"user_id": user, "weekday": 0, "start_minute": 540, "end_minute": 1020})
    client.post("/records/commitments", json={"user_id": user, "title": "Appointment",
        "starts_at": "2027-01-04T10:00:00", "ends_at": "2027-01-04T11:00:00"})
    response = client.post("/schedules/suggest-input", json={"user_id": user, "timezone": "UTC",
        "horizon": {"start": "2027-01-04T08:00", "end": "2027-01-05T18:00"}})
    assert response.status_code == 200
    data = response.json()["input"]
    assert data["items"][0]["fixed_start"].startswith("2027-01-04T10:00")
    assert data["availability"][0]["start"].startswith("2027-01-04T09:00")
    assert client.post("/schedules/generate", json=data).status_code == 201

def test_daylight_saving_transition_rejected():
    data = sample()
    data["timezone"] = "America/New_York"
    data["horizon"] = {"start": "2027-03-13T08:00", "end": "2027-03-15T18:00"}
    with pytest.raises(ValueError):
        ScheduleInput.model_validate(data)
