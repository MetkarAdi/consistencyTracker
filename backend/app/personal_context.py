"""Personal context and goal lifecycle. Changes are reviewed before application."""
from datetime import date, datetime, timezone
from hashlib import sha256
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import (PersonalFact, PersonalGoal, PersonalChange, ConversationMemory,
    Conversation, MODELS, PlanningEvent, ScheduleActual, SyncEntity)
from app.planning_routes import user_exists

Category = Literal["routine", "preference", "commitment", "constraint", "priority", "decision"]
Certainty = Literal["confirmed", "inferred", "unknown"]
GoalStatus = Literal["active", "paused", "completed", "archived"]
Area = Literal["office", "academic", "fitness", "planning", "personal"]
Resource = Literal["office_tasks", "planning_tasks", "office_activity_logs", "study_sessions",
    "practice_records", "workouts", "activity_events", "planning_events", "schedule_actuals", "sync_activity"]
LINK_UNITS = {
    "office_tasks": {"tasks"}, "planning_tasks": {"tasks"}, "office_activity_logs": {"minutes", "sessions"},
    "study_sessions": {"minutes", "sessions"}, "practice_records": {"sessions"}, "workouts": {"sessions"},
    "activity_events": {"minutes", "sessions"}, "planning_events": {"minutes", "sessions"},
    "schedule_actuals": {"minutes", "tasks"}, "sync_activity": {"minutes", "sessions"},
}

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

class FactInput(StrictModel):
    category: Category
    content: str = Field(min_length=1, max_length=4000)
    certainty: Certainty = "unknown"
    areas: list[Area] = Field(default_factory=lambda: ["personal"], min_length=1, max_length=5)
    source: str | None = Field(default=None, max_length=120)

class Milestone(StrictModel):
    id: str = Field(default_factory=lambda: str(uuid4()), max_length=80)
    title: str = Field(min_length=1, max_length=255)
    deadline: date | None = None
    complete: bool = False

class GoalLink(StrictModel):
    resource: Resource
    record_id: str = Field(min_length=1, max_length=80)

class GoalInput(StrictModel):
    objective: str = Field(min_length=1, max_length=255)
    reason: str = Field(default="", max_length=4000)
    areas: list[Area] = Field(default_factory=lambda: ["personal"], min_length=1, max_length=5)
    deadline: date | None = None
    priority: int = Field(default=3, ge=1, le=5)
    status: GoalStatus = "active"
    progress_mode: Literal["milestones", "linked", "manual"] = "milestones"
    target_value: float = Field(default=100, gt=0)
    unit: Literal["minutes", "sessions", "tasks"] = "sessions"
    manual_progress: float = Field(default=0, ge=0, le=100)
    milestones: list[Milestone] = Field(default_factory=list, max_length=100)
    links: list[GoalLink] = Field(default_factory=list, max_length=500)

class ChangeInput(StrictModel):
    kind: Literal["fact", "goal"]
    operation: Literal["create", "update", "archive"]
    record_id: int | None = Field(default=None, gt=0)
    base_revision: int | None = Field(default=None, gt=0)
    values: dict = Field(default_factory=dict)

class MemoryEdit(StrictModel):
    revision: int = Field(gt=0)
    state: dict
    confirmed: bool = False

def fingerprint(text):
    return sha256(" ".join(text.casefold().split()).encode()).hexdigest()

def model_values(row):
    return jsonable_encoder({c.key: getattr(row, c.key) for c in row.__table__.columns
                             if c.key not in ("fingerprint", "user_id")})

def find_record(db, user, kind, id, lock=False):
    model = PersonalFact if kind == "fact" else PersonalGoal
    row = db.scalar(select(model).where(model.id == id).with_for_update()) if lock else db.get(model, id)
    if not row or row.user_id != user:
        raise HTTPException(404, "Personal record not found")
    return row

def linked_value(db, user, link, unit):
    """Return a contribution from an existing source, or None if it was removed."""
    resource, id = link["resource"], link["record_id"]
    if resource == "sync_activity":
        row = db.get(SyncEntity, (user, id))
        if not row or row.kind != "activity":
            return None
        data = row.payload
    else:
        try:
            id = int(id)
        except ValueError:
            return None
        model = {"planning_events": PlanningEvent, "schedule_actuals": ScheduleActual}.get(resource) or MODELS.get(resource)
        row = db.get(model, id) if model else None
        if not row or row.user_id != user or getattr(row, "archived_at", None):
            return None
        data = row.payload if resource == "planning_events" else {
            c.key: getattr(row, c.key) for c in row.__table__.columns}
    if unit not in LINK_UNITS[resource]:
        return None
    if unit == "minutes":
        if resource == "planning_events" and row.kind == "fitness":
            return None
        if resource in ("office_activity_logs", "study_sessions", "activity_events", "sync_activity", "planning_events", "schedule_actuals"):
            return max(0, data.get("actual_minutes", data.get("minutes", 0)) or 0)
        return 0
    if unit == "tasks":
        if resource in ("office_tasks", "planning_tasks"):
            return int((data.get("status") or "").lower() in ("done", "complete", "completed"))
        if resource == "schedule_actuals":
            return int(bool(data.get("complete")))
        return 0
    if resource in ("office_tasks", "planning_tasks"):
        return 0
    if resource == "planning_events":
        if "attended" in data:
            return int(bool(data["attended"]))
        return int(data.get("status") != "not_started" and (data.get("minutes") or 0) > 0)
    return 1

def progress(db, user, goal):
    if goal["progress_mode"] == "manual":
        return {"percent": goal["manual_progress"], "missing_links": 0}
    if goal["progress_mode"] == "milestones":
        milestones = goal["milestones"]
        return {"percent": round(100 * sum(bool(m["complete"]) for m in milestones) / len(milestones), 1)
                if milestones else 0, "missing_links": 0}
    values = [linked_value(db, user, link, goal["unit"]) for link in goal["links"]]
    total = sum(v for v in values if v is not None)
    return {"percent": round(min(100, 100 * total / goal["target_value"]), 1),
            "total": total, "missing_links": sum(v is None for v in values)}

def prepare_change(db, user, body: ChangeInput, source="user"):
    user_exists(db, user)
    row = None
    previous = None
    if body.operation == "create":
        if body.record_id is not None or body.base_revision is not None:
            raise HTTPException(422, "New records cannot specify an existing revision")
    else:
        if not body.record_id or not body.base_revision:
            raise HTTPException(422, "Record ID and revision are required")
        row = find_record(db, user, body.kind, body.record_id)
        if row.revision != body.base_revision:
            raise HTTPException(409, "Record changed. Reload before proposing an edit.")
        previous = model_values(row)
    if body.operation == "archive":
        values = {}
    else:
        schema = FactInput if body.kind == "fact" else GoalInput
        existing = {k: v for k, v in (previous or {}).items() if k in schema.model_fields}
        try:
            values = schema.model_validate({**existing, **body.values}).model_dump(mode="json")
        except ValidationError as exc:
            raise HTTPException(422, str(exc)) from exc
        if body.kind == "fact":
            values["areas"] = list(dict.fromkeys(values["areas"]))
            values["content"] = values["content"].strip()
            if not values["content"]:
                raise HTTPException(422, "Content cannot be blank")
            if source == "ai" and values["certainty"] == "confirmed":
                values["certainty"] = "inferred"
            if source == "ai":
                values["source"] = "AI proposal"
            key = fingerprint(values["content"])
            duplicate = db.scalar(select(PersonalFact).where(PersonalFact.user_id == user,
                PersonalFact.category == values["category"], PersonalFact.fingerprint == key))
        else:
            values["areas"] = list(dict.fromkeys(values["areas"]))
            values["objective"] = values["objective"].strip()
            if not values["objective"]:
                raise HTTPException(422, "Objective cannot be blank")
            for link in values["links"]:
                if link["resource"] != "sync_activity":
                    try:
                        link["record_id"] = str(int(link["record_id"]))
                    except ValueError as exc:
                        raise HTTPException(422, "Record ID must be an integer") from exc
            links = [(l["resource"], l["record_id"]) for l in values["links"]]
            if len(set(links)) != len(links) or len({m["id"] for m in values["milestones"]}) != len(values["milestones"]):
                raise HTTPException(422, "Duplicate links or milestones")
            # Validate existence independently of the chosen progress unit.
            for link in values["links"]:
                if all(linked_value(db, user, link, unit) is None for unit in ("minutes", "sessions", "tasks")):
                    raise HTTPException(422, "Linked record does not exist in this workspace")
                if values["progress_mode"] == "linked" and linked_value(db, user, link, values["unit"]) is None:
                    raise HTTPException(422, "Linked record is incompatible with the goal's progress unit")
            if values["status"] == "completed" and progress(db, user, values)["percent"] < 100:
                raise HTTPException(422, "Goal must reach 100% before completion")
            key = fingerprint(values["objective"])
            duplicate = db.scalar(select(PersonalGoal).where(PersonalGoal.user_id == user, PersonalGoal.fingerprint == key))
        if duplicate and (row is None or duplicate.id != row.id):
            raise HTTPException(409, "A matching record already exists. Edit the existing record.")
    return {"kind": body.kind, "operation": body.operation, "record_id": body.record_id,
            "base_revision": body.base_revision, "values": values}, previous

def stage(db, user, body, source="user"):
    normalized, previous = prepare_change(db, user, body, source)
    pending = db.scalars(select(PersonalChange).where(PersonalChange.user_id == user,
        PersonalChange.kind == body.kind, PersonalChange.state == "pending"))
    for other in pending:
        if body.record_id and other.record_id == body.record_id:
            raise HTTPException(409, "A change for this record is already pending")
        if body.operation == "create" and other.operation == "create":
            key = "content" if body.kind == "fact" else "objective"
            same_category = body.kind == "goal" or other.values.get("category") == normalized["values"].get("category")
            if same_category and fingerprint(other.values.get(key, "")) == fingerprint(normalized["values"].get(key, "")):
                raise HTTPException(409, "A matching proposal is already pending")
    row = PersonalChange(user_id=user, kind=body.kind, operation=body.operation, record_id=body.record_id,
        base_revision=body.base_revision, values=normalized["values"], previous=previous,
        source=source, state="pending")
    db.add(row)
    db.flush()
    return row

def change_body(row):
    return ChangeInput(kind=row.kind, operation=row.operation, record_id=row.record_id,
                       base_revision=row.base_revision, values=row.values)

def decide(db, user, change, confirmed, reviewed_fact=False, approve=True, actor="user"):
    if not confirmed or change.state != "pending":
        raise HTTPException(409, "Explicit confirmation of a pending change is required")
    if approve:
        from app.activity_audit import log_change
        before = None
        if change.record_id:
            before = model_values(find_record(db, user, change.kind, change.record_id, lock=True))
        body = change_body(change)
        normalized, _ = prepare_change(db, user, body)
        values = normalized["values"]
        if change.kind == "fact" and change.operation != "archive" and values["certainty"] == "confirmed" and not reviewed_fact:
            raise HTTPException(409, "Confirm this information as a fact explicitly")
        model = PersonalFact if change.kind == "fact" else PersonalGoal
        row = find_record(db, user, change.kind, change.record_id) if change.record_id else model(user_id=user)
        now = datetime.now(timezone.utc)
        if change.operation == "archive":
            if change.kind == "fact":
                row.archived_at = now
            else:
                row.status = "archived"
        else:
            for key, value in values.items():
                if key == "deadline" and value:
                    value = date.fromisoformat(value)
                setattr(row, key, value)
            row.fingerprint = fingerprint(values["content"] if change.kind == "fact" else values["objective"])
            if change.kind == "goal":
                row.completed_at = now if values["status"] == "completed" else None
            else:
                row.archived_at = None
        row.revision = (row.revision or 0) + 1
        db.add(row)
        try:
            db.flush()
        except IntegrityError as exc:
            raise HTTPException(409, "A matching record already exists") from exc
        change.record_id = row.id
        log_change(db, user, actor, change.source, change.operation, "personal_" + change.kind + "s",
                   row.id, f"Approved {change.kind} {change.operation}", before, model_values(row))
    change.state = "approved" if approve else "rejected"
    change.decided_at = datetime.now(timezone.utc)
    db.flush()
    return change

def goal_view(db, row):
    data = model_values(row)
    data["progress"] = progress(db, row.user_id, data)
    return data

def memory_view(db, conversation_id):
    row = db.get(ConversationMemory, conversation_id)
    return {"revision": row.revision, "state": row.state} if row else {"revision": 0, "state": {}}

def remember_turn(db, conversation_id, reply, action_ids):
    row = db.get(ConversationMemory, conversation_id)
    if not row:
        row = ConversationMemory(conversation_id=conversation_id, state={}, revision=0)
        db.add(row)
    state = dict(row.state or {})
    turns = list(state.get("turns", []))
    turns.append({"intent": reply["intent"][:500], "modules": reply["modules"][:10],
        "inferences": [{"label": f["label"], "value": f["value"], "certainty": "inferred"} for f in reply["fields"][:30]],
        "unknowns": reply["questions"][:30], "proposal_ids": action_ids[:30]})
    state["turns"] = turns[-20:]
    row.state, row.revision, row.updated_at = state, row.revision + 1, datetime.now(timezone.utc)

def personal_context(db, user, area=None, limit=40):
    facts = list(db.scalars(select(PersonalFact).where(PersonalFact.user_id == user,
        PersonalFact.archived_at.is_(None)).order_by(PersonalFact.revision.desc(), PersonalFact.id.desc()).limit(300)))
    goals = list(db.scalars(select(PersonalGoal).where(PersonalGoal.user_id == user,
        PersonalGoal.status != "archived").order_by(PersonalGoal.priority.desc(), PersonalGoal.id.desc()).limit(150)))
    relevant = lambda r: area in (None, "planning") or area in r.areas or "personal" in r.areas
    return {"facts": [model_values(r) for r in facts if relevant(r)][:limit],
            "goals": [goal_view(db, r) for r in goals if relevant(r)][:limit]}

def memory_state(db, user, limit=5):
    rows = db.execute(select(ConversationMemory, Conversation).join(Conversation,
        ConversationMemory.conversation_id == Conversation.id).where(Conversation.user_id == user)
        .order_by(ConversationMemory.updated_at.desc()).limit(limit))
    return [{"conversation_id": c.id, "title": c.title, "revision": m.revision, "state": m.state}
            for m, c in rows]

class MemoryTurn(StrictModel):
    intent: str = Field(max_length=500)
    modules: list[str] = Field(default_factory=list, max_length=10)
    inferences: list[dict] = Field(default_factory=list, max_length=30)
    unknowns: list[str] = Field(default_factory=list, max_length=30)
    proposal_ids: list[int] = Field(default_factory=list, max_length=30)

class MemoryState(StrictModel):
    turns: list[MemoryTurn] = Field(default_factory=list, max_length=20)

    def model_dump(self, **kwargs):
        data = super().model_dump(**kwargs)
        for turn in data["turns"]:
            turn["inferences"] = [{"label": str(f.get("label", ""))[:120], "value": str(f.get("value", ""))[:2000],
                                   "certainty": "inferred"} for f in turn["inferences"]]
        return data
