from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.crud import session
from app.models import PersonalFact, PersonalGoal, PersonalChange, Conversation, ConversationMemory, MODELS, PlanningEvent, ScheduleActual, SyncEntity
from app.personal_context import (ChangeInput, MemoryEdit, MemoryState, stage, decide, model_values,
    goal_view, memory_state, memory_view)
from app.planning_routes import user_exists

router = APIRouter(prefix="/personal-context")

class Decision(BaseModel):
    user_id: int = Field(gt=0)
    confirmed: bool = False
    reviewed_fact: bool = False

class Proposal(BaseModel):
    user_id: int = Field(gt=0)
    change: ChangeInput

def change_view(row):
    return {k: getattr(row, k) for k in ("id", "kind", "operation", "record_id", "base_revision",
        "values", "previous", "source", "state", "created_at", "decided_at")}

@router.get("")
def get_context(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    facts = db.scalars(select(PersonalFact).where(PersonalFact.user_id == user_id).order_by(PersonalFact.id.desc()))
    goals = db.scalars(select(PersonalGoal).where(PersonalGoal.user_id == user_id).order_by(PersonalGoal.priority.desc(), PersonalGoal.id.desc()))
    return {"facts": [model_values(r) for r in facts], "goals": [goal_view(db, r) for r in goals],
            "changes": [change_view(r) for r in db.scalars(select(PersonalChange).where(
                PersonalChange.user_id == user_id).order_by(PersonalChange.id.desc()))]}

@router.post("/changes", status_code=201)
def propose(body: Proposal, db: Session = Depends(session)):
    row = stage(db, body.user_id, body.change)
    db.commit()
    return change_view(row)

@router.post("/changes/{id}/{decision}")
def decide_change(id: int, decision: Literal["approve", "reject"], body: Decision, db: Session = Depends(session)):
    row = db.scalar(select(PersonalChange).where(PersonalChange.id == id).with_for_update())
    if not row or row.user_id != body.user_id:
        raise HTTPException(404, "Change not found")
    decide(db, body.user_id, row, body.confirmed, body.reviewed_fact, decision == "approve")
    db.commit()
    return change_view(row)

LINK_MODELS = {"planning_events": PlanningEvent, "schedule_actuals": ScheduleActual}
LINK_TABLES = ("office_tasks", "planning_tasks", "office_activity_logs", "study_sessions", "practice_records",
               "workouts", "activity_events")

@router.get("/link-options")
def link_options(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    result = []
    for name in (*LINK_TABLES, *LINK_MODELS):
        model = LINK_MODELS.get(name) or MODELS[name]
        query = select(model).where(model.user_id == user_id)
        if hasattr(model, "archived_at"):
            query = query.where(model.archived_at.is_(None))
        for row in db.scalars(query.order_by(model.id.desc())):
            title = getattr(row, "title", None) or getattr(row, "name", None)
            if not title and hasattr(row, "payload"):
                title = row.payload.get("title") or row.payload.get("day")
            result.append({"resource": name, "record_id": str(row.id), "label": str(title or name + " #" + str(row.id))})
    for row in db.scalars(select(SyncEntity).where(SyncEntity.user_id == user_id, SyncEntity.kind == "activity")
                          .order_by(SyncEntity.updated_at.desc())):
        result.append({"resource": "sync_activity", "record_id": row.id,
                       "label": str(row.payload.get("area", "activity")) + " · " + str(row.payload.get("day", ""))})
    return result

@router.get("/memories")
def memories(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    return memory_state(db, user_id, limit=None)

@router.put("/memories/{conversation_id}")
def edit_memory(conversation_id: int, user_id: int, body: MemoryEdit, db: Session = Depends(session)):
    conversation = db.get(Conversation, conversation_id)
    row = db.get(ConversationMemory, conversation_id)
    if not conversation or conversation.user_id != user_id or not row:
        raise HTTPException(404, "Conversation memory not found")
    if not body.confirmed or row.revision != body.revision:
        raise HTTPException(409, "Confirm the edit and reload if the memory changed")
    try:
        state = MemoryState.model_validate(body.state).model_dump(mode="json")
    except ValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    before = {"revision": row.revision, "state": row.state}
    row.state, row.revision, row.updated_at = state, row.revision + 1, datetime.now(timezone.utc)
    from app.activity_audit import log_change
    log_change(db, user_id, "user", "personal_context", "update", "conversation_memory", conversation_id,
               "Edited structured conversation memory", before, {"revision": row.revision, "state": state})
    db.commit()
    return {"revision": row.revision, "state": row.state}
