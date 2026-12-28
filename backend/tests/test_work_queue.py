from datetime import datetime, timedelta, timezone
from uuid import uuid4
from sqlalchemy.orm import sessionmaker
from app.crud import session
from app.main import app
from app.models import WorkItem, StagedUpload
from app.work_queue import run_one, cleanup_uploads
from test_records import client, make_record


def factory():
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    engine = db.get_bind()
    dependency.close()
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


def test_document_job_survives_submission_and_processes_upload(client, monkeypatch):
    user = make_record(client, "users")["id"]
    content = b"Math syllabus"
    upload = client.post("/jobs/uploads", json={"user_id": user, "filename": "math.txt", "size": len(content)}).json()
    path = f"/jobs/uploads/{upload['id']}/parts/0?user_id={user}"
    assert client.put(path, content=content).status_code == 200
    assert client.put(path, content=content).status_code == 200
    monkeypatch.setattr("app.document_routes.generate", lambda *a, **kw: {
        "status": "proposed", "attempts": [], "proposal": {"subjects": [{"label": "Math", "units": []}]}})
    body = {"id": str(uuid4()), "user_id": user, "operation": "documents.extract", "upload_id": upload["id"]}
    assert client.post("/jobs", json=body).status_code == 202
    assert client.post("/jobs", json=body).json()["state"] == "queued"
    f = factory()
    assert run_one(f)
    result = client.get(f"/jobs/{body['id']}", params={"user_id": user}).json()
    assert result["state"] == "succeeded", result
    assert result["result"]["document"]["subjects"][0]["label"] == "Math"
    assert not run_one(f)


def test_upload_cleanup_retains_active_work(client):
    user = make_record(client, "users")["id"]
    upload = client.post("/jobs/uploads", json={"user_id": user, "filename": "x.txt", "size": 1}).json()["id"]
    client.put(f"/jobs/uploads/{upload}/parts/0?user_id={user}", content=b"x")
    f = factory()
    with f.begin() as db:
        db.get(StagedUpload, upload).created_at = datetime.now(timezone.utc) - timedelta(days=2)
    job = client.post("/jobs", json={"user_id": user, "operation": "documents.extract", "upload_id": upload}).json()
    assert cleanup_uploads(f) == 0
    with f.begin() as db:
        db.get(WorkItem, job["id"]).state = "failed"
    assert cleanup_uploads(f) == 1


def test_conversation_attachment_job_uses_saved_target(client):
    user = make_record(client, "users")["id"]
    conversation = client.post("/conversations", json={"user_id": user}).json()["id"]
    content = b"Study notes"
    upload = client.post("/jobs/uploads", json={"user_id": user, "filename": "notes.txt", "size": len(content)}).json()
    client.put(f"/jobs/uploads/{upload['id']}/parts/0?user_id={user}", content=content)
    job = client.post("/jobs", json={"user_id": user, "operation": "conversation.attach",
        "target_id": conversation, "upload_id": upload["id"]}).json()
    assert run_one(factory())
    result = client.get(f"/jobs/{job['id']}", params={"user_id": user}).json()
    assert result["state"] == "succeeded", result
    thread = client.get(f"/conversations/{conversation}", params={"user_id": user}).json()
    assert thread["attachments"][0]["filename"] == "notes.txt"


def test_failed_chat_job_keeps_message_and_supports_retry(client, monkeypatch):
    from test_conversations import mock_reply
    user = make_record(client, "users")["id"]
    conversation = client.post("/conversations", json={"user_id": user}).json()["id"]
    mock_reply(monkeypatch, lambda *a, **kw: {"status": "failed", "attempts": []})
    job = client.post("/jobs", json={"user_id": user, "operation": "conversation.send",
        "target_id": conversation, "payload": {"text": "Plan a study session"}}).json()
    assert run_one(factory())
    result = client.get(f"/jobs/{job['id']}", params={"user_id": user}).json()
    assert result["state"] == "failed" and "Your message was saved" in result["error"]
    messages = client.get(f"/conversations/{conversation}", params={"user_id": user}).json()["messages"]
    assert [m["role"] for m in messages] == ["user"]
    mock_reply(monkeypatch, lambda *a, **kw: {"status": "proposed", "attempts": [], "proposal": {
        "answer": "Which subject?", "intent": "study", "modules": ["academic"],
        "fields": [], "questions": ["Which subject?"], "proposals": []}})
    retry = client.post("/jobs", json={"user_id": user, "operation": "conversation.retry",
        "target_id": conversation, "payload": {}}).json()
    assert run_one(factory())
    assert client.get(f"/jobs/{retry['id']}", params={"user_id": user}).json()["state"] == "succeeded"
