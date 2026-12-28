from hashlib import sha256
import json
from sqlalchemy import select
from app.models import StoredDocument
from test_records import client, make_record


def test_supabase_storage_roundtrip_adapter(monkeypatch):
    import httpx
    from app import document_storage
    from types import SimpleNamespace
    settings = SimpleNamespace(supabase_url="https://example.invalid",
        supabase_service_role_key="test", supabase_storage_bucket="documents")
    calls = []
    def request(method, url, **kwargs):
        calls.append((method, url, kwargs.get("content")))
        return httpx.Response(200, content=b"original")
    monkeypatch.setattr(document_storage, "get_settings", lambda: settings)
    monkeypatch.setattr(document_storage.httpx, "request", request)
    stored = document_storage.store_original(1, "abc", b"original", "text/plain")
    assert stored["storage_backend"] == "supabase" and stored["object_path"] == "1/abc"
    assert document_storage.storage_request("GET", "documents", "1/abc") == b"original"
    assert calls[0][1].endswith("/object/documents/1/abc")
    assert calls[1][1].endswith("/object/authenticated/documents/1/abc")


def test_original_is_saved_in_database(client):
    user = make_record(client, "users")["id"]
    content = b"Math syllabus"
    approval = {
        "user_id": user, "filename": "math.txt", "approved": True,
        "fingerprint": sha256(content).hexdigest(),
        "document": {"subjects": [{"label": "Math"}]},
    }
    response = client.post("/documents/approve-with-original",
        data={"approval": json.dumps(approval)},
        files={"file": ("math.txt", content, "text/plain")})
    assert response.status_code == 201, response.text
    from app.crud import session
    from app.main import app
    db = next(app.dependency_overrides[session]())
    try:
        row = db.scalar(select(StoredDocument).where(
            StoredDocument.import_id == response.json()["import_id"]))
        assert row is not None
        assert row.storage_backend == "database"
        assert row.content == content
        assert row.bucket is None
    finally:
        db.close()
