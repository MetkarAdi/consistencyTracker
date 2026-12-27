"""Revision-based synchronization for activity logs and reminders."""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.crud import session
from app.models import SyncEntity, SyncChange, SyncReceipt, MODELS
from app.sync_schemas import Push
from app.planning_routes import user_exists

router = APIRouter(prefix="/sync")

def entity_view(row):
    return {"entity_id": row.id, "kind": row.kind, "revision": row.revision, "payload": row.payload}


@router.post("/push")
def push(body: Push, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    results = []
    for op in body.operations:
        # Serialize changes for one workspace so the change cursor advances in commit order.
        db.execute(select(MODELS["users"]).where(MODELS["users"].id == body.user_id).with_for_update())
        operation_id, entity_id = str(op.operation_id), str(op.entity_id)
        receipt = db.get(SyncReceipt, (body.user_id, operation_id))
        if receipt:
            results.append(receipt.result)
            db.commit()
            continue
        row = db.get(SyncEntity, (body.user_id, entity_id))
        if (row and (row.revision != op.base_revision or row.kind != op.kind)) or (
            not row and op.base_revision != 0):
            results.append({"operation_id": operation_id, "status": "conflict",
                            "current": entity_view(row) if row else None})
            db.commit()
            continue
        if not row:
            row = SyncEntity(user_id=body.user_id, id=entity_id, kind=op.kind, revision=0)
            db.add(row)
        row.revision += 1
        row.payload = op.payload
        row.updated_at = datetime.now(timezone.utc)
        db.add(SyncChange(user_id=body.user_id, entity_id=entity_id, kind=op.kind,
                          revision=row.revision, payload=op.payload))
        result = {"operation_id": operation_id, "status": "applied", "current": entity_view(row)}
        db.add(SyncReceipt(user_id=body.user_id, operation_id=operation_id, result=result))
        db.commit()
        results.append(result)
    return {"results": results}


@router.get("/changes")
def changes(user_id: int, after: int = 0, db: Session = Depends(session)):
    user_exists(db, user_id)
    rows = list(db.scalars(select(SyncChange).where(SyncChange.user_id == user_id,
        SyncChange.id > max(0, after)).order_by(SyncChange.id).limit(500)))
    return {"changes": [{"cursor": r.id, "entity_id": r.entity_id, "kind": r.kind,
        "revision": r.revision, "payload": r.payload} for r in rows],
        "cursor": rows[-1].id if rows else after, "more": len(rows) == 500}
