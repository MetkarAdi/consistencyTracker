"""PostgreSQL-backed work queue. Upload parts survive web and worker restarts."""
import asyncio
import json
import logging
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from app.crud import session
from app.db import SessionLocal
from app.models import WorkItem, StagedUpload, UploadPart
from app.planning_routes import user_exists

router = APIRouter(prefix="/jobs")
log = logging.getLogger(__name__)
UTC = timezone.utc
CHUNK = 1024 * 1024
MAX_FILE = 20 * CHUNK
Operation = Literal["conversation.send", "conversation.retry", "conversation.attach",
                    "documents.extract", "documents.approve_original", "planning.generate",
                    "analytics.report", "progression.challenges"]
TARGETED = {"conversation.send", "conversation.retry", "conversation.attach"}
WITH_UPLOAD = {"conversation.attach", "documents.extract", "documents.approve_original"}


class UploadStart(BaseModel):
    user_id: int = Field(gt=0)
    filename: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0, le=MAX_FILE)


class Submit(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    user_id: int = Field(gt=0)
    operation: Operation
    target_id: int | None = Field(default=None, gt=0)
    upload_id: UUID | None = None
    payload: dict = Field(default_factory=dict)


def view(row):
    return {k: getattr(row, k) for k in ("id", "operation", "target_id", "state", "result", "error",
                                         "created_at", "finished_at")}


def upload_for(db, id, user):
    row = db.get(StagedUpload, str(id))
    if not row or row.user_id != user:
        raise HTTPException(404, "Upload not found")
    return row


def upload_bytes(db, row):
    parts = list(db.scalars(select(UploadPart).where(UploadPart.upload_id == row.id).order_by(UploadPart.part)))
    if [p.part for p in parts] != list(range((row.size + CHUNK - 1) // CHUNK)):
        raise HTTPException(409, "Upload is incomplete")
    data = b"".join(p.content for p in parts)
    if len(data) != row.size:
        raise HTTPException(409, "Upload size does not match")
    return data


@router.post("/uploads", status_code=201)
def start_upload(body: UploadStart, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    filename = Path(body.filename.replace("\\", "/")).name
    if not filename:
        raise HTTPException(422, "Filename is required")
    row = StagedUpload(id=str(uuid4()), user_id=body.user_id, filename=filename, size=body.size)
    db.add(row)
    db.commit()
    return {"id": row.id, "chunk_size": CHUNK}


@router.put("/uploads/{id}/parts/{part}")
async def put_part(id: UUID, part: int, request: Request, user_id: int, db: Session = Depends(session)):
    row = upload_for(db, id, user_id)
    expected = min(CHUNK, row.size - part * CHUNK)
    if part < 0 or expected <= 0:
        raise HTTPException(422, "Invalid part number")
    data = await request.body()
    if len(data) != expected:
        raise HTTPException(422, "Invalid part size")
    existing = db.get(UploadPart, (row.id, part))
    if existing and existing.content != data:
        raise HTTPException(409, "Part already exists with different content")
    if not existing:
        db.add(UploadPart(upload_id=row.id, part=part, content=data))
        db.commit()
    return {"part": part}


@router.post("", status_code=202)
def submit(body: Submit, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    if body.operation in TARGETED and not body.target_id:
        raise HTTPException(422, "A conversation is required")
    if body.operation in WITH_UPLOAD and not body.upload_id:
        raise HTTPException(422, "An upload is required")
    if len(json.dumps(body.payload)) > 1_000_000:
        raise HTTPException(413, "Job payload is too large")
    if body.upload_id:
        upload_bytes(db, upload_for(db, body.upload_id, body.user_id))
    existing = db.get(WorkItem, str(body.id))
    if existing:
        if (existing.user_id != body.user_id or existing.operation != body.operation or
            existing.target_id != body.target_id or existing.payload != body.payload or
            existing.upload_id != (str(body.upload_id) if body.upload_id else None)):
            raise HTTPException(409, "Job ID already used")
        return view(existing)
    row = WorkItem(id=str(body.id), user_id=body.user_id, operation=body.operation, target_id=body.target_id,
                   upload_id=str(body.upload_id) if body.upload_id else None, payload=body.payload, state="queued")
    db.add(row)
    db.commit()
    return view(row)


@router.get("/{id}")
def get_job(id: UUID, user_id: int, response: Response, db: Session = Depends(session)):
    response.headers["Cache-Control"] = "no-store"
    row = db.get(WorkItem, str(id))
    if not row or row.user_id != user_id:
        raise HTTPException(404, "Job not found")
    return view(row)


@router.get("")
def list_jobs(user_id: int, target_id: int, response: Response, db: Session = Depends(session)):
    response.headers["Cache-Control"] = "no-store"
    user_exists(db, user_id)
    return [{"id": r.id, "operation": r.operation, "state": r.state, "error": r.error}
            for r in db.scalars(select(WorkItem).where(WorkItem.user_id == user_id,
                WorkItem.target_id == target_id).order_by(WorkItem.created_at.desc(), WorkItem.id.desc()).limit(10))]


def dispatch_path(row):
    paths = {"conversation.send": f"/conversations/{row.target_id}/messages",
             "conversation.retry": f"/conversations/{row.target_id}/retry",
             "conversation.attach": f"/conversations/{row.target_id}/attachments",
             "documents.extract": "/documents/extract", "documents.approve_original": "/documents/approve-with-original",
             "planning.generate": "/planning/generate", "analytics.report": "/analytics/reports",
             "progression.challenges": "/progression/challenges/generate"}
    return paths[row.operation]


def run_one(factory=SessionLocal):
    now = datetime.now(UTC)
    with factory.begin() as db:
        # A terminated worker may have committed domain changes already. Never replay it automatically.
        db.execute(update(WorkItem).where(WorkItem.state == "running", WorkItem.lease_until < now)
                   .values(state="interrupted", error="Worker stopped during processing. Check the workspace before retrying.",
                           finished_at=now, lease_until=None))
        candidates = list(db.scalars(select(WorkItem.id).where(WorkItem.state == "queued")
                                     .order_by(WorkItem.created_at, WorkItem.id).limit(20)))
        id = None
        for candidate in candidates:
            result = db.execute(update(WorkItem).where(WorkItem.id == candidate, WorkItem.state == "queued")
                .values(state="running", lease_until=now + timedelta(minutes=30)))
            if result.rowcount == 1:
                id = candidate
                break
    if not id:
        return False
    try:
        from app.main import app
        with factory() as db:
            row = db.get(WorkItem, id)
            path = dispatch_path(row)
            payload = {**row.payload, "user_id": row.user_id}
            upload = upload_for(db, row.upload_id, row.user_id) if row.upload_id else None
            filename = upload.filename if upload else None
            content = upload_bytes(db, upload) if upload else None
            operation = row.operation

        async def invoke():
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://worker", headers={"X-Request-ID": id}) as client:
                if operation == "documents.approve_original":
                    return await client.post(path, data={"approval": json.dumps(payload)},
                                             files={"file": (filename, content)})
                if operation in ("documents.extract", "conversation.attach"):
                    return await client.post(path, data={"user_id": str(payload["user_id"])},
                                             files={"file": (filename, content)})
                return await client.post(path, json=payload)
        response = asyncio.run(invoke())
        if not response.is_success:
            log.warning("Background operation failed", extra={"job_id": id, "status": response.status_code, "endpoint": path})
        content_type = response.headers.get("content-type", "").lower()
        result = None
        if "application/json" in content_type or "+json" in content_type:
            try:
                result = response.json()
            except ValueError:
                if response.is_success:
                    raise
                log.exception("Background operation returned invalid JSON", extra={"job_id": id})
        if response.is_success and result is None:
            raise ValueError("Background operation returned an unexpected response")
        with factory.begin() as db:
            row = db.get(WorkItem, id)
            row.state = "succeeded" if response.is_success else "failed"
            row.result = result if response.is_success else None
            row.error = None if response.is_success else (
                result.get("detail") if isinstance(result, dict) and isinstance(result.get("detail"), str)
                else f"Request failed ({response.status_code}).")
            row.finished_at, row.lease_until = datetime.now(UTC), None
    except Exception:
        log.exception("Work item %s failed", id)
        with factory.begin() as db:
            row = db.get(WorkItem, id)
            row.state, row.error = "interrupted", "Processing stopped. Check the workspace before retrying."
            row.finished_at, row.lease_until = datetime.now(UTC), None
    return True


def cleanup_uploads(factory=SessionLocal):
    """Remove expired staging data after all associated work has finished."""
    cutoff = datetime.now(UTC) - timedelta(hours=24)
    with factory.begin() as db:
        active = select(WorkItem.upload_id).where(WorkItem.state.in_(["queued", "running"]),
                                                  WorkItem.upload_id.is_not(None))
        ids = list(db.scalars(select(StagedUpload.id).where(StagedUpload.created_at < cutoff,
                            StagedUpload.id.not_in(active)).limit(100)))
        if ids:
            db.execute(delete(UploadPart).where(UploadPart.upload_id.in_(ids)))
            db.execute(delete(StagedUpload).where(StagedUpload.id.in_(ids)))
    return len(ids)
