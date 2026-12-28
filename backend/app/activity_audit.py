"""Change provenance and conservative, conflict-checked reversions."""
from datetime import date, datetime, timezone
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import Date, DateTime, select
from app.models import ActivityAudit, MODELS, SPECS, WorkspaceNote

SAFE_RESOURCES = frozenset({
    "planning_tasks", "office_tasks", "commitments", "study_sessions", "workouts",
    "office_activity_logs", "daily_logs", "activity_events", "practice_records",
})


def capture(row):
    def normalized(value):
        if isinstance(value, datetime):
            return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)).isoformat()
        if isinstance(value, date):
            return value.isoformat()
        return value
    return {c.key: normalized(getattr(row, c.key)) for c in row.__table__.columns}


def log_change(db, user, actor, source, action, resource, record_id, reason, before, after, reversible=False):
    if user is None:
        return
    db.add(ActivityAudit(user_id=user, actor=actor or "unknown", source=source, action=action,
                         resource=resource, record_id=str(record_id), reason=reason,
                         before=jsonable_encoder(before), after=jsonable_encoder(after),
                         reversible=reversible))


def revert(db, user, audit_id):
    from app.crud import snapshot
    audit = db.scalar(select(ActivityAudit).where(ActivityAudit.id == audit_id,
        ActivityAudit.user_id == user).with_for_update())
    if not audit:
        raise HTTPException(404, "Change not found")
    if not audit.reversible or audit.reverted_at or audit.resource not in SAFE_RESOURCES | {"workspace_notes"}:
        raise HTTPException(409, "This change cannot be reverted safely")
    model = WorkspaceNote if audit.resource == "workspace_notes" else MODELS[audit.resource]
    row = db.scalar(select(model).where(model.id == int(audit.record_id), model.user_id == user).with_for_update())
    if not row or capture(row) != audit.after:
        raise HTTPException(409, "The record changed after this action. Review the current record first.")
    later = db.scalar(select(ActivityAudit.id).where(ActivityAudit.user_id == user,
        ActivityAudit.resource == audit.resource, ActivityAudit.record_id == audit.record_id,
        ActivityAudit.id > audit.id).limit(1))
    if later:
        raise HTTPException(409, "A later change exists for this record")
    before = capture(row)
    if audit.action == "create":
        if audit.resource in MODELS:
            for table, fields in SPECS.items():
                if table == "users":
                    continue
                for field, kind in fields.items():
                    if kind == "ref:" + audit.resource:
                        dependent = MODELS[table]
                        if db.scalar(select(dependent.id).where(getattr(dependent, field) == row.id,
                                    dependent.archived_at.is_(None)).limit(1)):
                            raise HTTPException(409, "Other active records depend on this record")
            from app.models import PersonalGoal
            for goal in db.scalars(select(PersonalGoal).where(PersonalGoal.user_id == user, PersonalGoal.status != "archived")):
                if any(link.get("resource") == audit.resource and str(link.get("record_id")) == audit.record_id
                       for link in (goal.links or [])):
                    raise HTTPException(409, "A goal links to this record")
        row.archived_at = datetime.now(timezone.utc)
    elif audit.action in ("update", "archive") and audit.before:
        for field, kind in SPECS.get(audit.resource, {}).items():
            value = audit.before.get(field)
            if kind.startswith("ref:") and value is not None:
                target = MODELS[kind[4:]]
                ref = db.get(target, value)
                if not ref or ref.user_id != user or ref.archived_at is not None:
                    raise HTTPException(409, "A previous reference is no longer available")
        for key, value in audit.before.items():
            if key in ("id", "user_id", "created_at"):
                continue
            column = row.__table__.columns[key]
            if value is not None and isinstance(column.type, DateTime):
                value = datetime.fromisoformat(value)
            elif value is not None and isinstance(column.type, Date):
                value = date.fromisoformat(value)
            setattr(row, key, value)
    else:
        raise HTTPException(409, "No safe inverse is available")
    db.flush()
    after = capture(row)
    audit.reverted_at = datetime.now(timezone.utc)
    if audit.resource in MODELS:
        snapshot(db, audit.resource, row, "revert", audit=False)
    log_change(db, user, "user", "activity_centre", "revert", audit.resource, row.id,
               f"Reverted change #{audit.id}", before, after)
    db.commit()
    return {"reverted": audit.id}
