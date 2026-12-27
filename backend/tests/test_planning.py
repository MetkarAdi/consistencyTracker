from unittest.mock import patch
from test_records import client, make_record


def academic_setup(client):
    user = make_record(client, "users")["id"]
    subject = client.post("/records/subjects", json={"user_id": user, "name": "Math", "term": "1"}).json()
    topic = client.post("/records/topics", json={"user_id": user, "subject_id": subject["id"], "name": "Matrices"}).json()
    client.post("/records/exams", json={"user_id": user, "subject_id": subject["id"], "title": "Final", "exam_date": "2027-01-05"})
    return user, topic["id"]


def study(topic, minutes=30):
    return {"explanation": "Prioritize the exam", "blocks": [
        {"topic_id": topic, "day": "2027-01-02", "minutes": minutes,
         "mode": "practice", "explanation": "Practice recall"}]}


def test_academic_versions_and_adaptation(client):
    user, topic = academic_setup(client)
    request = {"user_id": user, "kind": "academic", "study": {"minutes_by_day": {"2027-01-02": 40}}}
    result = {"status": "proposed", "proposal": study(topic), "attempts": []}
    with patch("app.planning_routes.generate", return_value=result) as ai:
        first = client.post("/planning/generate", json=request)
    assert first.status_code == 201, first.text
    v = first.json()
    assert client.get("/planning/active/academic", params={"user_id": user}).json() is None
    assert client.post(f"/planning/versions/{v['id']}/approve", json={"user_id": user}).status_code == 409
    assert client.post(f"/planning/versions/{v['id']}/approve", json={"user_id": user, "approved": True}).status_code == 200
    event = {"user_id": user, "topic_id": topic, "day": "2027-01-02", "mode": "practice",
             "minutes": 30, "confidence": 2, "difficulty": 4, "status": "in_progress"}
    assert client.post("/planning/events/academic", json=event).status_code == 201
    with patch("app.planning_routes.generate", return_value=result) as ai:
        adapted = client.post("/planning/generate", json={**request, "parent_id": v["id"]})
        assert ai.call_args.args[2]["planning"]["data"]["progress"][0]["confidence"] == 2
    assert adapted.status_code == 201
    assert adapted.json()["parent_id"] == v["id"]
    assert client.get("/planning/active/academic", params={"user_id": user}).json()["id"] == v["id"]
    bad = client.post(f"/planning/versions/{v['id']}/edit", json={"user_id": user, "proposal": study(topic, 45)})
    assert bad.status_code == 422
    edited = client.post(f"/planning/versions/{v['id']}/edit", json={"user_id": user, "proposal": study(topic, 20)})
    assert edited.status_code == 201
    assert client.post(f"/planning/versions/{edited.json()['id']}/approve", json={"user_id": user, "approved": True}).status_code == 200
    assert len(client.get("/planning/versions", params={"user_id": user}).json()) == 3


def test_exam_deadline_and_foreign_topic(client):
    user, topic = academic_setup(client)
    request = {"user_id": user, "kind": "academic", "study": {"minutes_by_day": {"2027-01-05": 40}}}
    proposal = study(topic)
    proposal["blocks"][0]["day"] = "2027-01-05"
    with patch("app.planning_routes.generate", return_value={"status": "proposed", "proposal": proposal, "attempts": []}):
        assert client.post("/planning/generate", json=request).status_code == 422
    other = make_record(client, "users")["id"]
    event = {"user_id": other, "topic_id": topic, "day": "2027-01-02", "mode": "learning",
             "minutes": 10, "status": "complete"}
    assert client.post("/planning/events/academic", json=event).status_code == 404


def test_fitness_workflow_and_limits(client):
    user = make_record(client, "users")["id"]
    equipment = client.post("/records/equipment", json={"user_id": user, "name": "Dumbbell"}).json()
    exercise = client.post("/records/exercises", json={"user_id": user, "name": "Row", "equipment_id": equipment["id"]}).json()["id"]
    client.post("/records/restrictions", json={"user_id": user, "description": "Reviewed limitation", "active": True})
    request = {"user_id": user, "kind": "fitness", "fitness": {"days": ["2027-01-02", "2027-01-04"],
        "allowed_exercise_ids": [exercise], "max_minutes": 30, "goals": "Strength", "restrictions_reviewed": True}}
    proposal = {"explanation": "Conservative volume", "days": [{"day": "2027-01-04", "explanation": "Rest between days",
        "exercises": [{"exercise_id": exercise, "sets": 2, "reps": 8, "load_kg": None, "target_rpe": 6,
                       "explanation": "Start easy"}]}]}
    result = {"status": "proposed", "proposal": proposal, "attempts": []}
    with patch("app.planning_routes.generate", return_value=result):
        response = client.post("/planning/generate", json=request)
    assert response.status_code == 201, response.text
    version = response.json()["id"]
    assert client.post(f"/planning/versions/{version}/approve", json={"user_id": user, "approved": True}).status_code == 200
    unsafe = {**proposal, "days": [{**proposal["days"][0], "exercises": [
        {**proposal["days"][0]["exercises"][0], "load_kg": 100}]}]}
    assert client.post(f"/planning/versions/{version}/edit", json={"user_id": user, "proposal": unsafe}).status_code == 422
    event = {"user_id": user, "day": "2027-01-02", "attended": True, "recovery": 2,
             "sets": [{"exercise_id": exercise, "set_number": i, "reps": 8, "load_kg": 10, "rpe": 9} for i in (1, 2)]}
    assert client.post("/planning/events/fitness", json=event).status_code == 201
    assert client.post(f"/planning/versions/{version}/edit", json={"user_id": user, "proposal": proposal}).status_code == 422
    reduced = {**proposal, "days": [{**proposal["days"][0], "exercises": [
        {**proposal["days"][0]["exercises"][0], "sets": 1, "reps": 6}]}]}
    assert client.post(f"/planning/versions/{version}/edit", json={"user_id": user, "proposal": reduced}).status_code == 201


def test_provider_failure_leaves_no_plan(client):
    user, topic = academic_setup(client)
    request = {"user_id": user, "kind": "academic", "study": {"minutes_by_day": {"2027-01-02": 30}}}
    with patch("app.planning_routes.generate", return_value={"status": "failed", "proposal": None, "attempts": []}):
        assert client.post("/planning/generate", json=request).status_code == 503
    assert client.get("/planning/versions", params={"user_id": user}).json() == []

def test_conservative_progression_and_rest():
    from app.planning_routes import validate
    from fastapi import HTTPException
    import pytest
    ctx = {"exercises": [{"id": 1}], "restrictions": [], "history": [
        {"day": d, "attended": True, "recovery": 4,
         "sets": [{"exercise_id": 1, "load_kg": 20, "reps": 8, "rpe": 6}]}
        for d in ("2027-01-01", "2027-01-03")]}
    limits = {"days": ["2027-01-05", "2027-01-06"], "allowed_exercise_ids": [1],
              "max_minutes": 30, "goals": "Strength"}
    day = {"day": "2027-01-05", "explanation": "Easy progression", "exercises": [
        {"exercise_id": 1, "sets": 2, "reps": 8, "load_kg": 20.5,
         "target_rpe": 6, "explanation": "Small increase"}]}
    proposal = {"explanation": "Progress gradually", "days": [day]}
    assert validate("fitness", proposal, limits, ctx)["days"][0]["exercises"][0]["load_kg"] == 20.5
    with pytest.raises(HTTPException):
        validate("fitness", {**proposal, "days": [day, {**day, "day": "2027-01-06"}]}, limits, ctx)
    day["exercises"][0]["load_kg"] = 22
    with pytest.raises(HTTPException):
        validate("fitness", proposal, limits, ctx)
