from hashlib import sha256
import json
from sqlalchemy import select
from app.models import StoredDocument
from test_records import client, make_record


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
