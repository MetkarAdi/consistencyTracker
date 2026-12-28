"""Manage durable automations and review their notifications."""
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.crud import session, snapshot, input_schema
from app.models import Automation, AutomationNotice, AutomationRun, MODELS
from app.automation import AutomationConfig, UTC, next_time, ended
from app.planning_routes import user_exists
from app.activity_audit import log_change

router = APIRouter(prefix="/automations")
Kind = Literal["morning", "evening", "weekly", "monitor"]
Permission = Literal["observe", "recommend", "execute"]

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

class Create(Strict):
    user_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=120)
    kind: Kind
    permission: Permission = "observe"
    enabled: bool = False
    config: AutomationConfig = Field(default_factory=AutomationConfig)

class Edit(Strict):
    user_id: int = Field(gt=0)
    revision: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=120)
    permission: Permission
    enabled: bool
    config: AutomationConfig

class Decision(Strict):
    user_id: int = Field(gt=0)
    confirmed: bool = False
    title: str | None = Field(default=None, min_length=1, max_length=255)
    duration_minutes: int | None = Field(default=None, ge=5, le=1440)

def view(row):
    return {k: getattr(row, k) for k in ("id", "name", "kind", "permission", "enabled", "config",
        "revision", "next_run_at", "failures", "last_error", "created_at")}

def notice_view(row):
    return {k: getattr(row, k) for k in ("id", "automation_id", "title", "explanation", "evidence",
        "recommendation", "proposal", "state", "task_id", "created_at")}

def configuration(row):
    return {k: getattr(row, k) for k in ("name", "kind", "permission", "enabled", "config", "revision")}

def job_for(db, id, user):
    row = db.scalar(select(Automation).where(Automation.id == id, Automation.user_id == user).with_for_update())
    if not row:
        raise HTTPException(404, "Automation not found")
    return row

def notice_for(db, id, user):
    row = db.scalar(select(AutomationNotice).where(AutomationNotice.id == id,
        AutomationNotice.user_id == user).with_for_update())
    if not row:
        raise HTTPException(404, "Notification not found")
    return row

@router.get("")
def list_jobs(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    return [view(r) for r in db.scalars(select(Automation).where(Automation.user_id == user_id).order_by(Automation.id))]

@router.post("", status_code=201)
def create_job(body: Create, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    if not body.name.strip():
        raise HTTPException(422, "Name cannot be blank")
    if any(r.name.casefold().strip() == body.name.casefold().strip() for r in
           db.scalars(select(Automation).where(Automation.user_id == body.user_id))):
        raise HTTPException(409, "An automation with that name already exists")
    now = datetime.now(UTC)
    row = Automation(user_id=body.user_id, name=body.name.strip(), kind=body.kind,
        permission=body.permission, enabled=body.enabled, config=body.config.model_dump(), state={},
        revision=1, failures=0, next_run_at=(now if body.kind == "monitor" else next_time(body.kind, body.config, now)) if body.enabled else None)
    db.add(row)
    db.flush()
    log_change(db, body.user_id, "user", "automation", "create", "automations", row.id,
               f"Created automation {row.name}", None, configuration(row))
    db.commit()
    return view(row)

@router.put("/{id}")
def edit_job(id: int, body: Edit, db: Session = Depends(session)):
    row = job_for(db, id, body.user_id)
    if row.revision != body.revision:
        raise HTTPException(409, "Automation changed. Reload before editing.")
    if not body.name.strip():
        raise HTTPException(422, "Name cannot be blank")
    if any(r.id != id and r.name.casefold().strip() == body.name.casefold().strip() for r in
           db.scalars(select(Automation).where(Automation.user_id == body.user_id))):
        raise HTTPException(409, "An automation with that name already exists")
    before = configuration(row)
    changed = row.config != body.config.model_dump() or row.enabled != body.enabled
    row.name, row.permission, row.enabled = body.name.strip(), body.permission, body.enabled
    row.config, row.revision = body.config.model_dump(), row.revision + 1
    if changed:
        row.state = {}
        now = datetime.now(UTC)
        row.next_run_at = (now if row.kind == "monitor" else next_time(row.kind, body.config, now)) if row.enabled else None
    row.lease_token = row.lease_until = None
    log_change(db, body.user_id, "user", "automation", "update", "automations", row.id,
               f"Updated automation {row.name}", before, configuration(row))
    db.commit()
    return view(row)

@router.post("/{id}/run")
def run_now(id: int, body: Decision, db: Session = Depends(session)):
    row = job_for(db, id, body.user_id)
    if not body.confirmed or not row.enabled:
        raise HTTPException(409, "Enable and confirm the automation before queuing a run")
    if row.lease_token:
        raise HTTPException(409, "Automation is currently running")
    row.next_run_at = datetime.now(UTC)
    log_change(db, body.user_id, "user", "automation", "queue", "automations", row.id,
               f"Queued automation {row.name}", None, {"state": "queued"})
    db.commit()
    return view(row)

@router.get("/{id}/runs")
def run_history(id: int, user_id: int, db: Session = Depends(session)):
    job_for(db, id, user_id)
    return [{k: getattr(r, k) for k in ("id", "scheduled_at", "finished_at", "notification_count")}
            for r in db.scalars(select(AutomationRun).where(AutomationRun.automation_id == id)
                                .order_by(AutomationRun.id.desc()).limit(100))]

@router.get("/notices")
def list_notices(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    return [notice_view(r) for r in db.scalars(select(AutomationNotice).where(AutomationNotice.user_id == user_id)
        .order_by(AutomationNotice.id.desc()).limit(200))]

@router.post("/notices/{id}/{action}")
def notice_action(id: int, action: Literal["read", "dismiss", "approve"], body: Decision,
                  db: Session = Depends(session)):
    row = notice_for(db, id, body.user_id)
    if action in ("read", "dismiss"):
        if row.state not in ("approved", "dismissed"):
            row.state = "read" if action == "read" else "dismissed"
    else:
        job = job_for(db, row.automation_id, body.user_id)
        if not body.confirmed or not job.enabled or job.permission != "execute" or not row.proposal or row.state in ("approved", "dismissed"):
            raise HTTPException(409, "An enabled Execute automation and explicit approval are required")
        values = {**row.proposal, "user_id": body.user_id}
        if body.title is not None:
            values["title"] = body.title.strip()
        if body.duration_minutes is not None:
            values["duration_minutes"] = body.duration_minutes
        if not values["title"].strip():
            raise HTTPException(422, "Task title cannot be blank")
        model = MODELS["planning_tasks"]
        if any(not ended(t.status) and (t.title or "").strip().casefold() == values["title"].strip().casefold()
               for t in db.scalars(select(model).where(model.user_id == body.user_id, model.archived_at.is_(None)))):
            raise HTTPException(409, "A matching open task already exists")
        task = model(**input_schema("planning_tasks").model_validate(values).model_dump())
        db.add(task)
        db.flush()
        snapshot(db, "planning_tasks", task, "create", actor="automation", source="automation",
                 reason=row.explanation)
        row.task_id, row.state = task.id, "approved"
    db.commit()
    return notice_view(row)
