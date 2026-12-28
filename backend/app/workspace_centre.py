"""Workspace-wide activity, discovery and personal interface preferences."""
from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select, or_, func
from sqlalchemy.orm import Session
from app.crud import session, input_schema, snapshot
from app.activity_audit import capture, log_change, revert
from app.models import (ActivityAudit, WorkspaceNote, NotificationPreference, DashboardLayout,
    Conversation, ConversationMessage, ConversationAction, ConversationAttachment, PersonalGoal,
    PersonalChange, Automation, AutomationRun, AutomationNotice, ReviewProposal, PlanningVersion,
    ScheduleVersion, AcademicImport, MODELS)
from app.planning_routes import user_exists, owned_rows
from app.personal_context import ChangeInput, stage

router = APIRouter(prefix="/workspace")
UTC = timezone.utc
WIDGETS = ("priorities", "commitments", "schedule", "progress", "approvals", "upcoming", "quick_actions")


def items(db, model, user, *conditions, limit=100):
    return list(db.scalars(select(model).where(model.user_id == user, *conditions)
                           .order_by(model.id.desc()).limit(limit)))


def pending_items(db, user):
    result = []
    query = select(ConversationAction, Conversation).join(ConversationMessage,
        ConversationAction.message_id == ConversationMessage.id).join(Conversation,
        ConversationMessage.conversation_id == Conversation.id).where(
        Conversation.user_id == user, ConversationAction.state == "pending").order_by(ConversationAction.id.desc())
    for a, c in db.execute(query):
        result.append({"key": f"proposal:{a.id}", "title": a.title, "kind": "proposal",
            "actor": a.initiated_by or "unknown", "href": f"/?conversation={c.id}", "created_at": None})
    for r in items(db, PersonalChange, user, PersonalChange.state == "pending"):
        result.append({"key": f"personal:{r.id}", "title": f"{r.operation.title()} {r.kind}", "kind": "approval",
                       "actor": r.source, "href": "/context?tab=changes", "created_at": r.created_at})
    for model, kind, href in ((ReviewProposal, "weekly review", "/analytics"),
                              (PlanningVersion, "plan", "/university"),
                              (ScheduleVersion, "schedule", "/planner")):
        for r in items(db, model, user, model.state == "draft"):
            dest = "/fitness" if model is PlanningVersion and r.kind == "fitness" else href
            result.append({"key": f"{kind}:{r.id}", "title": f"{kind.title()} draft", "kind": "approval",
                           "actor": "planning", "href": dest, "created_at": r.created_at})
    return result


def notices(db, user):
    result = []
    for r in items(db, AutomationNotice, user):
        result.append({"key": f"notice:{r.id}", "title": r.title, "kind": "pattern",
            "actor": "automation", "description": r.explanation, "recommendation": r.recommendation,
            "href": "/automations", "created_at": r.created_at, "default_state":
                "dismissed" if r.state in ("dismissed", "approved") else r.state})
    return result


def notification_items(db, user):
    prefs = {p.source_key: p for p in items(db, NotificationPreference, user, limit=10000)}
    result = []
    now = datetime.now(UTC)
    for item in pending_items(db, user) + notices(db, user):
        pref = prefs.get(item["key"])
        state = pref.state if pref else item.get("default_state", "unread")
        until = pref.snoozed_until if pref else None
        if state == "snoozed" and until:
            until = until.replace(tzinfo=UTC) if until.tzinfo is None else until
            if until <= now:
                state, until = "unread", None
        result.append({**item, "state": state, "snoozed_until": until})
    return result


def audit_view(r):
    return {k: getattr(r, k) for k in ("id", "actor", "source", "action", "resource", "record_id",
               "reason", "before", "after", "reversible", "reverted_at", "created_at")}


@router.get("/activity")
def activity(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    agents = []
    query = select(ConversationMessage, Conversation).join(Conversation,
        ConversationMessage.conversation_id == Conversation.id).where(Conversation.user_id == user_id,
        ConversationMessage.role == "assistant").order_by(ConversationMessage.id.desc()).limit(100)
    for m, c in db.execute(query):
        trace = (m.details or {}).get("orchestration", {})
        for a in trace.get("agents", []):
            agents.append({"key": f"agent:{m.id}:{a['agent']}", "actor": a["agent"], "status": a["status"],
                "summary": a.get("summary") or "Specialist review unavailable", "created_at": m.created_at,
                "href": f"/?conversation={c.id}"})
        if trace.get("supervisor"):
            agents.append({"key": f"supervisor:{m.id}", "actor": "supervisor", "status": trace["supervisor"],
                "summary": "Coordinated specialist recommendations" +
                    (". " + " ".join(trace.get("conflicts", [])) if trace.get("conflicts") else ""),
                "created_at": m.created_at, "href": f"/?conversation={c.id}"})
    for r in items(db, ReviewProposal, user_id):
        report = (r.metrics or {}).get("report", {})
        findings = report.get("findings", [])
        agents.append({"key": f"review:{r.id}", "actor": "analytics", "status": r.state,
            "summary": f"Weekly review for {r.week_start}. " + " ".join(f["text"] for f in findings),
            "created_at": r.created_at, "href": "/analytics"})
    runs = []
    for run, job in db.execute(select(AutomationRun, Automation).join(Automation,
        AutomationRun.automation_id == Automation.id).where(Automation.user_id == user_id)
        .order_by(AutomationRun.id.desc()).limit(100)):
        runs.append({"id": run.id, "name": job.name, "finished_at": run.finished_at,
                     "notification_count": run.notification_count, "href": "/automations"})
    audits = [audit_view(r) for r in items(db, ActivityAudit, user_id)]
    total = db.scalar(select(func.count()).select_from(ActivityAudit).where(ActivityAudit.user_id == user_id))
    recommendations = []
    for n in notices(db, user_id):
        if n.get("recommendation"):
            recommendations.append({"key": "recommendation:" + n["key"], "title": n["title"],
                "description": n["recommendation"], "actor": n["actor"], "href": n["href"]})
    for r in items(db, ReviewProposal, user_id):
        for index, s in enumerate(r.suggestions or []):
            recommendations.append({"key": f"review:{r.id}:{index}", "title": s.get("title", "Weekly recommendation"),
                "description": s.get("action", ""), "actor": "analytics", "href": "/analytics"})
    model = MODELS["recommendations"]
    for r in items(db, model, user_id, model.archived_at.is_(None)):
        recommendations.append({"key": f"legacy:{r.id}", "title": "Workspace recommendation",
            "description": r.content, "actor": "unknown", "href": "/analytics"})
    return {"agents": agents, "pending": pending_items(db, user_id), "patterns": notices(db, user_id),
            "recommendations": recommendations,
            "runs": runs, "changes": audits, "change_count": total}


@router.get("/activity/changes")
def change_page(user_id: int, offset: int = Query(default=0, ge=0), db: Session = Depends(session)):
    user_exists(db, user_id)
    return [audit_view(r) for r in db.scalars(select(ActivityAudit).where(ActivityAudit.user_id == user_id)
            .order_by(ActivityAudit.id.desc()).offset(offset).limit(100))]


@router.get("/activity/changes/{audit_id}")
def change_detail(audit_id: int, user_id: int, db: Session = Depends(session)):
    row = db.scalar(select(ActivityAudit).where(ActivityAudit.id == audit_id, ActivityAudit.user_id == user_id))
    if not row:
        raise HTTPException(404, "Change not found")
    return audit_view(row)


class Confirm(BaseModel):
    user_id: int = Field(gt=0)
    confirmed: bool = False


@router.post("/activity/{audit_id}/revert")
def undo(audit_id: int, body: Confirm, db: Session = Depends(session)):
    if not body.confirmed:
        raise HTTPException(409, "Confirm the reversal first")
    return revert(db, body.user_id, audit_id)


class QuickAdd(BaseModel):
    user_id: int = Field(gt=0)
    kind: Literal["goal", "task", "note", "study", "workout", "commitment"]
    fields: dict
    timezone_name: str = Field(default="UTC", max_length=100)


class NoteInput(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    body: str = Field(default="", max_length=20000)


@router.post("/quick-add", status_code=201)
def quick_add(body: QuickAdd, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    if body.kind == "goal":
        change = stage(db, body.user_id, ChangeInput(kind="goal", operation="create", values=body.fields), "quick_add")
        db.commit()
        return {"id": change.id, "href": "/context?tab=changes", "pending": True}
    if body.kind == "note":
        try:
            values = NoteInput.model_validate(body.fields)
        except ValidationError as exc:
            raise HTTPException(422, "Enter a note title and valid text") from exc
        row = WorkspaceNote(user_id=body.user_id, **values.model_dump())
        db.add(row)
        db.flush()
        log_change(db, body.user_id, "user", "quick_add", "create", "workspace_notes", row.id,
                   "Created note", None, capture(row), True)
        db.commit()
        return {"id": row.id, "href": f"/notes?id={row.id}", "pending": False}
    table, href = {"task": ("planning_tasks", "/planner"), "study": ("study_sessions", "/university"),
                   "workout": ("workouts", "/fitness"), "commitment": ("commitments", "/planner")}[body.kind]
    try:
        try:
            zone = ZoneInfo(body.timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Choose a valid timezone") from exc
        values = input_schema(table).model_validate({**body.fields, "user_id": body.user_id}).model_dump()
        for field, typ in __import__("app.models", fromlist=["SPECS"]).SPECS[table].items():
            if typ.startswith("ref:") and values[field] not in {r.id for r in owned_rows(db, typ[4:], body.user_id)}:
                raise ValueError("Choose an existing record in this workspace")
        if table == "study_sessions" and values["minutes"] <= 0:
            raise ValueError("Study minutes must be positive")
        if table == "planning_tasks" and values["duration_minutes"] <= 0:
            raise ValueError("Duration must be positive")
        # SQLite drops offsets from DateTime columns. Preserve the local
        # wall time used by the existing analytics and record views.
        if db.get_bind().dialect.name == "sqlite":
            for key, value in values.items():
                if isinstance(value, datetime) and value.tzinfo:
                    values[key] = value.astimezone(zone).replace(tzinfo=None)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc)) from exc
    row = MODELS[table](**values)
    db.add(row)
    db.flush()
    snapshot(db, table, row, "create", source="quick_add")
    db.commit()
    return {"id": row.id, "href": href, "pending": False}


@router.get("/notes")
def notes(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    return [{k: getattr(r, k) for k in ("id", "title", "body", "created_at")}
            for r in items(db, WorkspaceNote, user_id, WorkspaceNote.archived_at.is_(None))]


class NoteEdit(NoteInput):
    user_id: int = Field(gt=0)


@router.put("/notes/{id}")
def edit_note(id: int, body: NoteEdit, db: Session = Depends(session)):
    row = db.scalar(select(WorkspaceNote).where(WorkspaceNote.id == id, WorkspaceNote.user_id == body.user_id,
                    WorkspaceNote.archived_at.is_(None)).with_for_update())
    if not row:
        raise HTTPException(404, "Note not found")
    before = capture(row)
    row.title, row.body = body.title, body.body
    log_change(db, body.user_id, "user", "notes", "update", "workspace_notes", id,
               "Edited note", before, capture(row), True)
    db.commit()
    return {"id": id}


class NotificationAction(BaseModel):
    user_id: int = Field(gt=0)
    key: str = Field(max_length=120)
    state: Literal["read", "dismissed", "snoozed", "unread"]
    snooze_hours: int = Field(default=24, ge=1, le=720)


@router.get("/notifications")
def notifications(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    return notification_items(db, user_id)


@router.post("/notifications")
def notification_action(body: NotificationAction, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    if not any(i["key"] == body.key for i in notification_items(db, body.user_id)):
        raise HTTPException(404, "Notification not found")
    row = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == body.user_id,
                    NotificationPreference.source_key == body.key))
    if not row:
        row = NotificationPreference(user_id=body.user_id, source_key=body.key)
        db.add(row)
    row.state = body.state
    row.snoozed_until = datetime.now(UTC) + timedelta(hours=body.snooze_hours) if body.state == "snoozed" else None
    db.commit()
    return {"state": row.state, "snoozed_until": row.snoozed_until}


def default_widgets():
    return [{"id": k, "visible": True} for k in WIDGETS]


class Widget(BaseModel):
    id: str
    visible: bool


class Layout(BaseModel):
    user_id: int = Field(gt=0)
    revision: int = Field(ge=0)
    widgets: list[Widget]


@router.get("/dashboard-layout")
def get_layout(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    row = db.get(DashboardLayout, user_id)
    return {"widgets": row.widgets if row else default_widgets(), "revision": row.revision if row else 0}


@router.put("/dashboard-layout")
def save_layout(body: Layout, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    if len(body.widgets) != len(WIDGETS) or {w.id for w in body.widgets} != set(WIDGETS):
        raise HTTPException(422, "Include each supported widget exactly once")
    row = db.get(DashboardLayout, body.user_id, with_for_update=True)
    if (row.revision if row else 0) != body.revision:
        raise HTTPException(409, "Layout changed. Reload before saving.")
    if not row:
        row = DashboardLayout(user_id=body.user_id, revision=0)
        db.add(row)
    row.widgets = [w.model_dump() for w in body.widgets]
    row.revision += 1
    db.commit()
    return {"widgets": row.widgets, "revision": row.revision}


@router.get("/command")
def command(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    commitments = sorted(owned_rows(db, "commitments", user_id), key=lambda r: str(r.starts_at))
    return {"commitments": [{"id": r.id, "title": r.title, "starts_at": r.starts_at, "ends_at": r.ends_at}
                            for r in commitments], "approvals": pending_items(db, user_id),
            "goals": [{"id": r.id, "objective": r.objective, "status": r.status}
                      for r in items(db, PersonalGoal, user_id, PersonalGoal.status == "active")]}


@router.get("/search")
def search(user_id: int, q: str = Query(min_length=1, max_length=120), db: Session = Depends(session)):
    user_exists(db, user_id)
    term = q.strip()
    if not term:
        return []
    def matches(col):
        return col.icontains(term, autoescape=True)
    results = []
    def add(kind, id, title, excerpt, href):
        results.append({"key": f"{kind}:{id}", "kind": kind, "title": title or f"{kind} #{id}",
                        "excerpt": (excerpt or "")[:180], "href": href})
    for c in db.scalars(select(Conversation).where(Conversation.user_id == user_id,
        Conversation.id.in_(select(ConversationMessage.conversation_id).where(matches(ConversationMessage.content)))
        | matches(Conversation.title)).order_by(Conversation.id.desc()).limit(15)):
        add("conversation", c.id, c.title, "Conversation", f"/?conversation={c.id}")
    for r in items(db, PersonalGoal, user_id, PersonalGoal.status != "archived",
                   or_(matches(PersonalGoal.objective), matches(PersonalGoal.reason)), limit=15):
        add("goal", r.id, r.objective, r.reason, "/context")
    for table, href in (("planning_tasks", "/planner"), ("office_tasks", "/office")):
        model = MODELS[table]
        for r in items(db, model, user_id, model.archived_at.is_(None), matches(model.title), limit=15):
            add("task", f"{table}:{r.id}", r.title, r.status, f"{href}?record={table}#records")
    for r in items(db, WorkspaceNote, user_id, WorkspaceNote.archived_at.is_(None),
                   or_(matches(WorkspaceNote.title), matches(WorkspaceNote.body)), limit=15):
        add("note", r.id, r.title, r.body, f"/notes?id={r.id}")
    query = select(ConversationAttachment, Conversation).join(Conversation,
        ConversationAttachment.conversation_id == Conversation.id).where(Conversation.user_id == user_id,
        or_(matches(ConversationAttachment.filename), matches(ConversationAttachment.content))).order_by(
        ConversationAttachment.id.desc()).limit(15)
    for r, c in db.execute(query):
        add("document", r.id, r.filename, "Conversation attachment", f"/?conversation={c.id}")
    for r in items(db, AcademicImport, user_id, matches(AcademicImport.filename), limit=15):
        add("import", r.id, r.filename, "Academic document", "/university#document-import")
    for r in items(db, ActivityAudit, user_id, or_(matches(ActivityAudit.reason),
                   matches(ActivityAudit.actor), matches(ActivityAudit.resource)), limit=15):
        add("change", r.id, r.reason, f"{r.actor} · {r.action}", f"/activity-centre#change-{r.id}")
    for r in items(db, AutomationNotice, user_id, or_(matches(AutomationNotice.title),
                   matches(AutomationNotice.explanation)), limit=15):
        add("pattern", r.id, r.title, r.explanation, "/activity-centre?tab=patterns")
    return results
