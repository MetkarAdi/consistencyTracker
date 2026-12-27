from datetime import date
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.crud import session
from app.db import Base
from app.main import app
from app.models import MODELS, SPECS


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    def test_session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[session] = test_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def make_record(client, table, user_id=None):
    if table == "users":
        from app.crud import session
        from app.main import app
        generator = app.dependency_overrides[session]()
        db = next(generator)
        try:
            row = MODELS["users"](display_name="Example")
            db.add(row)
            db.commit()
            return {"id": row.id, "display_name": row.display_name}
        finally:
            generator.close()
    if table != "users" and user_id is None:
        user_id = make_record(client, "users")["id"]
    values = {} if table == "users" else {"user_id": user_id}
    for field, kind in SPECS[table].items():
        if kind.startswith("ref:"):
            values[field] = None if field == "parent_id" else make_record(client, kind[4:], user_id)["id"]
        elif kind in ("str", "text"):
            values[field] = "draft" if table == "plan_versions" and field == "state" else "Example"
        elif kind == "int":
            values[field] = {"start_minute": 60, "end_minute": 120}.get(field, 1)
        elif kind == "float":
            values[field] = 1.5
        elif kind == "bool":
            values[field] = True
        elif kind == "json":
            values[field] = {}
        elif kind == "date":
            values[field] = date(2026, 1, 1).isoformat()
        elif kind == "datetime":
            values[field] = "2026-01-01T10:00:00Z" if field != "ends_at" else "2026-01-01T11:00:00Z"
    response = client.post("/records/" + table, json=values)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize("table", [table for table in MODELS if table != "users"])
def test_crud_and_references(client, table):
    row = make_record(client, table)
    path = f"/records/{table}/{row['id']}"
    assert client.get(path).json()["id"] == row["id"]
    assert any(item["id"] == row["id"] for item in client.get("/records/" + table).json())
    field = next(key for key in SPECS[table] if key != "state")
    response = client.patch(path, json={field: row[field]})
    assert response.status_code == 200, response.text
    assert client.delete(path).status_code == 200
    assert all(item["id"] != row["id"] for item in client.get("/records/" + table).json())
    assert client.get(path).json()["archived_at"] is not None


def test_approved_plan_is_preserved(client):
    plan = make_record(client, "plan_versions")
    task = make_record(client, "planning_tasks", plan["user_id"])
    block = client.post("/records/schedule_blocks", json={
        "user_id": plan["user_id"], "plan_version_id": plan["id"], "task_id": task["id"],
        "starts_at": "2026-01-01T10:00:00Z", "ends_at": "2026-01-01T11:00:00Z"}).json()
    assert client.post(f"/records/plan-approval/{plan['id']}").status_code == 200
    assert client.patch(f"/records/plan_versions/{plan['id']}", json={"title": "Changed"}).status_code == 409
    assert client.delete(f"/records/schedule_blocks/{block['id']}").status_code == 409


def test_invalid_reference_and_ranges(client):
    user = make_record(client, "users")
    assert client.post("/records/availability", json={
        "user_id": user["id"], "weekday": 9, "start_minute": 60, "end_minute": 90}).status_code == 422
    assert client.post("/records/topics", json={
        "user_id": user["id"], "subject_id": 999999, "name": "Topic"}).status_code == 422
