"""Persistent, proposal-first conversational workspace."""
from datetime import datetime, timezone
from pathlib import Path
import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.orchestration import orchestrate, REFERENCE_RESOURCES
from app.crud import session, input_schema, snapshot
from app.activity_audit import capture, log_change
from app.documents import extract_text, MAX_BYTES
from app.models import (Conversation, ConversationMessage, ConversationAttachment,
    ConversationAction, AIUsage, MODELS, PlanningVersion, ScheduleVersion)
from app.planning_routes import user_exists, owned_rows, owned_version, context, validate
from app.planning_schemas import StudyLimits, FitnessLimits, StudyDraft, FitnessDraft
from app.schedule_schemas import ScheduleInput, Placement
from app.schedule_solver import solve, describe
from app.personal_context import (ChangeInput, prepare_change, stage, decide as decide_personal,
    remember_turn, memory_view, memory_state, personal_context)

router = APIRouter(prefix="/conversations")

class NewConversation(BaseModel):
    user_id: int = Field(gt=0)
    title: str = Field(default="New conversation", min_length=1, max_length=160)

class SendMessage(BaseModel):
    user_id: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=12000)
    timezone: str = "UTC"
    attachment_ids: list[int] = Field(default_factory=list, max_length=5)

class PreviewRequest(BaseModel):
    user_id: int = Field(gt=0)
    payload: dict

class Decision(BaseModel):
    user_id: int = Field(gt=0)
    confirmed: bool = False
    reviewed_exercises: bool = False
    reviewed_fact: bool = False

class RetryRequest(BaseModel):
    user_id: int = Field(gt=0)
    timezone: str = "UTC"

def conversation(db, id, user):
    row = db.get(Conversation, id)
    if not row or row.user_id != user:
        raise HTTPException(404, "Conversation not found")
    return row

def action_row(db, id, action_id, user):
    conversation(db, id, user)
    row = db.get(ConversationAction, action_id)
    message = db.get(ConversationMessage, row.message_id) if row else None
    if not message or message.conversation_id != id:
        raise HTTPException(404, "Proposal not found")
    return row

def action_view(row):
    return {k: getattr(row, k) for k in ("id", "kind", "title", "payload", "state", "result", "initiated_by")}

def view(db, row):
    messages = list(db.scalars(select(ConversationMessage).where(
        ConversationMessage.conversation_id == row.id).order_by(ConversationMessage.id)))
    attachments = list(db.scalars(select(ConversationAttachment).where(
        ConversationAttachment.conversation_id == row.id)))
    actions = list(db.scalars(select(ConversationAction).join(ConversationMessage,
        ConversationAction.message_id == ConversationMessage.id).where(ConversationMessage.conversation_id == row.id)))
    return {"id": row.id, "title": row.title, "updated_at": row.updated_at,
        "attachments": [{"id": a.id, "filename": a.filename, "message_id": a.message_id} for a in attachments],
        "messages": [{"id": m.id, "role": m.role, "content": m.content, "details": m.details,
                      "created_at": m.created_at, "actions": [action_view(a) for a in actions if a.message_id == m.id]}
                     for m in messages]}

@router.post("", status_code=201)
def create(body: NewConversation, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    row = Conversation(user_id=body.user_id, title=body.title)
    db.add(row)
    db.commit()
    return view(db, row)

@router.get("")
def list_conversations(user_id: int, db: Session = Depends(session)):
    return [{"id": r.id, "title": r.title, "updated_at": r.updated_at} for r in db.scalars(
        select(Conversation).where(Conversation.user_id == user_id).order_by(Conversation.updated_at.desc(), Conversation.id.desc()))]

@router.get("/{id}")
def get_conversation(id: int, user_id: int, db: Session = Depends(session)):
    return view(db, conversation(db, id, user_id))

@router.post("/{id}/attachments", status_code=201)
def attach(id: int, user_id: int = Form(...), file: UploadFile = File(...), db: Session = Depends(session)):
    conversation(db, id, user_id)
    name = Path(file.filename or "document").name[:255]
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File exceeds 20 MiB")
    try:
        content = extract_text(name, data)
    except Exception as exc:
        raise HTTPException(422, "Could not read file. Check its format and OCR availability.") from exc
    if not content.strip() or len(content) > 100000:
        raise HTTPException(422, "Document must contain text and be at most 100,000 characters")
    row = ConversationAttachment(conversation_id=id, filename=name, content=content)
    db.add(row)
    db.commit()
    return {"id": row.id, "filename": row.filename, "message_id": None}

@router.delete("/{id}/attachments/{attachment_id}", status_code=204)
def remove_attachment(id: int, attachment_id: int, user_id: int, db: Session = Depends(session)):
    conversation(db, id, user_id)
    row = db.get(ConversationAttachment, attachment_id)
    if not row or row.conversation_id != id or row.message_id is not None:
        raise HTTPException(404, "Pending attachment not found")
    db.delete(row)
    db.commit()

def chat_context(db, row, zone):
    """Shared conversation context, without fetching unrelated domain records."""
    recent = list(db.scalars(select(ConversationMessage).where(
        ConversationMessage.conversation_id == row.id).order_by(ConversationMessage.id.desc()).limit(20)))
    files = list(db.scalars(select(ConversationAttachment).where(
        ConversationAttachment.conversation_id == row.id, ConversationAttachment.message_id.is_not(None))
        .order_by(ConversationAttachment.id.desc()).limit(5)))
    actions = list(db.scalars(select(ConversationAction).where(
        ConversationAction.message_id.in_([m.id for m in recent]))))
    personal = personal_context(db, row.user_id, limit=10)
    return jsonable_encoder({"timezone": zone, "now": datetime.now(timezone.utc).isoformat(),
        "structured_memory": memory_view(db, row.id)["state"],
        "recent_discussions": [m for m in memory_state(db, row.user_id, 5) if m["conversation_id"] != row.id],
        "personal_index": {"fact_categories": [f["category"] for f in personal["facts"]],
            "goals": [{"objective": g["objective"], "areas": g["areas"], "status": g["status"]}
                      for g in personal["goals"]]},
        "history": [{"role": m.role, "text": m.content, "details": m.details,
                     "proposals": [{"kind": a.kind, "payload": a.payload, "state": a.state,
                                    "saved_id": (a.result or {}).get("saved_id")}
                                   for a in actions if a.message_id == m.id]} for m in reversed(recent)],
        "attachments": [{"filename": f.filename, "text": f.content[:12000]} for f in files]})


def respond(db, row, zone):
    result = orchestrate(db, row.user_id, zone, chat_context(db, row, zone),
                         lambda db, user, kind, payload: prepare(db, user, kind, payload, source="ai"))
    db.add(AIUsage(task="orchestration", attempts=result["attempts"]))
    if result["status"] != "proposed":
        db.commit()
        raise HTTPException(503, "AI is unavailable. Your message was saved. Retry the response.")
    reply = result["proposal"]
    details = {k: reply[k] for k in ("intent", "modules", "fields", "questions")}
    details["orchestration"] = result["orchestration"]
    message = ConversationMessage(conversation_id=row.id, role="assistant", content=reply["answer"], details=details)
    db.add(message)
    db.flush()
    actions = []
    for p in reply["proposals"]:
        action = ConversationAction(message_id=message.id, kind=p["kind"], title=p["title"],
                                    payload=p["payload"], state="pending", initiated_by=p.get("agent"))
        db.add(action)
        actions.append(action)
    db.flush()
    remember_turn(db, row.id, reply, [a.id for a in actions])
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return view(db, row)


@router.post("/{id}/messages")
def send(id: int, body: SendMessage, db: Session = Depends(session)):
    row = conversation(db, id, body.user_id)
    files = list(db.scalars(select(ConversationAttachment).where(
        ConversationAttachment.conversation_id == id, ConversationAttachment.id.in_(body.attachment_ids),
        ConversationAttachment.message_id.is_(None))))
    if len(files) != len(set(body.attachment_ids)):
        raise HTTPException(422, "An attachment is unavailable")
    msg = ConversationMessage(conversation_id=id, role="user", content=body.text, details={})
    if row.title == "New conversation":
        row.title = " ".join(body.text.split())[:160] or "New conversation"
    db.add(msg)
    db.flush()
    for f in files:
        f.message_id = msg.id
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return respond(db, row, body.timezone)

@router.post("/{id}/retry")
def retry(id: int, body: RetryRequest, db: Session = Depends(session)):
    row = conversation(db, id, body.user_id)
    last = db.scalar(select(ConversationMessage).where(ConversationMessage.conversation_id == id)
                     .order_by(ConversationMessage.id.desc()).limit(1))
    if not last or last.role != "user":
        raise HTTPException(409, "There is no unanswered message")
    return respond(db, row, body.timezone)

def prepare(db, user, kind, payload, source="user"):
    user_exists(db, user)
    try:
        if kind in ("fact", "goal"):
            body = ChangeInput.model_validate({**payload, "kind": kind})
            normalized, previous = prepare_change(db, user, body, source)
            normalized.pop("kind")
            return normalized, {"previous": previous}
        if kind == "record":
            table = payload.get("resource")
            if table not in REFERENCE_RESOURCES:
                raise ValueError("Choose a supported record resource")
            fields = input_schema(table).model_validate({**payload.get("fields", {}), "user_id": user}).model_dump(mode="json")
            from app.models import SPECS
            for field, typ in SPECS[table].items():
                if typ.startswith("ref:") and fields[field] not in {r.id for r in owned_rows(db, typ[4:], user)}:
                    raise ValueError("Choose an existing " + typ[4:])
            return {"resource": table, "fields": {k: v for k, v in fields.items() if k != "user_id"}}, {"table": table}
        if kind == "task":
            table = payload.get("resource") or ("office_tasks" if payload.get("project_id") else "planning_tasks")
            if table not in ("office_tasks", "planning_tasks"):
                raise ValueError("Choose a supported task resource")
            allowed = ("title", "project_id", "status") if table == "office_tasks" else ("title", "duration_minutes", "status")
            values = {k: payload[k] for k in allowed if k in payload}
            task_id = payload.get("task_id")
            if task_id is not None:
                existing = next((r for r in owned_rows(db, table, user) if r.id == task_id), None)
                if not existing:
                    raise ValueError("Task not found in this workspace")
                values = {**{k: getattr(existing, k) for k in allowed}, **values}
            values.setdefault("status", "open")
            values = input_schema(table).model_validate({**values, "user_id": user}).model_dump(mode="json")
            if table == "office_tasks" and values["project_id"] not in {r.id for r in owned_rows(db, "office_projects", user)}:
                raise ValueError("Choose an existing office project")
            if table == "planning_tasks" and values["duration_minutes"] <= 0:
                raise ValueError("Duration must be positive")
            normalized = {k: v for k, v in values.items() if k != "user_id"}
            if task_id is not None:
                normalized.update(task_id=task_id, resource=table)
            return normalized, {"table": table}
        if kind in ("academic", "fitness"):
            parent_id = payload.get("parent_id")
            if parent_id is not None and owned_version(db, parent_id, user).kind != kind:
                raise ValueError("Parent plan kind differs")
            limits_type = StudyLimits if kind == "academic" else FitnessLimits
            limits = limits_type.model_validate(payload.get("limits")).model_dump(mode="json")
            proposal = validate(kind, payload.get("proposal"), limits, context(db, user, kind))
            normalized = {"limits": limits, "proposal": proposal}
            if parent_id is not None:
                normalized["parent_id"] = parent_id
            return normalized, {}
        parent_id = payload.get("parent_id")
        if parent_id is not None:
            parent = db.get(ScheduleVersion, parent_id)
            if not parent or parent.user_id != user:
                raise ValueError("Parent schedule not found")
        request = ScheduleInput.model_validate({**payload, "user_id": user})
        result = solve(request)
        if result["status"] in ("infeasible", "timeout"):
            raise ValueError(json.dumps(result))
        normalized = request.model_dump(mode="json")
        if parent_id is not None:
            normalized["parent_id"] = parent_id
        return normalized, result
    except (ValueError, TypeError, KeyError, ValidationError) as exc:
        raise HTTPException(422, str(exc)) from exc

@router.post("/{id}/actions/{action_id}/preview")
def preview(id: int, action_id: int, body: PreviewRequest, db: Session = Depends(session)):
    row = action_row(db, id, action_id, body.user_id)
    if row.state != "pending":
        raise HTTPException(409, "Proposal has already been decided")
    payload, result = prepare(db, body.user_id, row.kind, body.payload)
    row.payload, row.result = payload, result
    db.commit()
    return action_view(row)

@router.post("/{id}/actions/{action_id}/{decision}")
def decide(id: int, action_id: int, decision: str, body: Decision, db: Session = Depends(session)):
    row = action_row(db, id, action_id, body.user_id)
    if not body.confirmed or row.state != "pending":
        raise HTTPException(409, "Explicit confirmation of a pending proposal is required")
    if decision == "reject":
        row.state = "rejected"
    elif decision == "approve":
        if row.result is None:
            raise HTTPException(409, "Preview and validate this proposal first")
        if row.kind in ("fact", "goal"):
            change = stage(db, body.user_id, ChangeInput.model_validate({**row.payload, "kind": row.kind}), "conversation")
            decide_personal(db, body.user_id, change, True, body.reviewed_fact, actor=row.initiated_by or "unknown")
            row.state = "approved"
            row.result = {**(row.result or {}), "saved_id": change.record_id}
            db.commit()
            return action_view(row)
        if row.kind == "record":
            values, info = prepare(db, body.user_id, row.kind, row.payload)
            table = info["table"]
            record = MODELS[table](user_id=body.user_id, **values["fields"])
            db.add(record)
            db.flush()
            snapshot(db, table, record, "create", actor=row.initiated_by or "unknown",
                     source="conversation", reason=row.title)
        elif row.kind == "task":
            values, info = prepare(db, body.user_id, row.kind, row.payload)
            table = info["table"]
            task_id = values.pop("task_id", None)
            values.pop("resource", None)
            if task_id is None:
                record = MODELS[table](user_id=body.user_id, **values)
                db.add(record)
            else:
                record = db.get(MODELS[table], task_id)
                before = capture(record)
                for key, value in values.items():
                    setattr(record, key, value)
            db.flush()
            snapshot(db, table, record, "update" if task_id is not None else "create",
                     before=before if task_id is not None else None, actor=row.initiated_by or "unknown",
                     source="conversation", reason=row.title)
        elif row.kind in ("academic", "fitness"):
            if row.kind == "fitness" and not body.reviewed_exercises:
                raise HTTPException(409, "Confirm the permitted exercises and restrictions before activation")
            limits = row.payload["limits"]
            proposal = validate(row.kind, row.payload["proposal"], limits, context(db, body.user_id, row.kind))
            record = PlanningVersion(user_id=body.user_id, kind=row.kind, state="approved", limits=limits,
                                     proposal=proposal, parent_id=row.payload.get("parent_id"),
                                     approved_at=datetime.now(timezone.utc))
            db.add(record)
        else:
            request = ScheduleInput.model_validate(row.payload)
            placements = [Placement(id=b["id"], start=b["start"]) for b in row.result["blocks"]]
            result = describe(request, placements, row.result.get("advice"), row.result["status"])
            record = ScheduleVersion(user_id=body.user_id, state="approved",
                                     parent_id=row.payload.get("parent_id"), request=request.model_dump(mode="json"),
                                      result=result, approved_at=datetime.now(timezone.utc))
            db.add(record)
        db.flush()
        if row.kind in ("academic", "fitness", "schedule"):
            log_change(db, body.user_id, row.initiated_by or "unknown", "conversation", "approve",
                       "schedule_versions" if row.kind == "schedule" else "planning_versions",
                       record.id, row.title, None, {"state": "approved"})
        row.state = "approved"
        row.result = {**(row.result or {}), "saved_id": record.id}
    else:
        raise HTTPException(404, "Unknown decision")
    db.commit()
    return action_view(row)
