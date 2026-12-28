"""Schedule proposal lifecycle and actual-activity replanning."""
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from math import ceil
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import generate
from app.crud import session
from app.models import ScheduleVersion, ScheduleActual, AIUsage, MODELS, PlanningVersion
from app.planning_routes import user_exists, owned_rows, context
from app.schedule_schemas import ScheduleInput, ScheduleEdit, Decision, Actual, Replan, Placement, Window, SeedRequest
from app.schedule_solver import solve, describe

router = APIRouter(prefix="/schedules")


def version(db, id, user):
    row = db.get(ScheduleVersion, id)
    if not row or row.user_id != user:
        raise HTTPException(404, "Schedule version not found")
    return row


def view(row):
    return {k: getattr(row, k) for k in ("id", "user_id", "parent_id", "state", "request",
                                         "result", "created_at", "approved_at")}


def create(db, body, parent=None):
    advice = None
    if body.ai_advice:
        response = generate("schedule_advice", "Suggest priority adjustments for these tasks and explain them. "
            "Use only existing task IDs. Respect stated priorities and deadlines. Do not schedule times.",
            {"schedule": body.model_dump(mode="json")})
        db.add(AIUsage(task="schedule_advice", attempts=response["attempts"]))
        if response["status"] == "proposed":
            ids = {i.id for i in body.items}
            proposal = response["proposal"]
            if all(i["id"] in ids for i in proposal["items"]) and len(
                {i["id"] for i in proposal["items"]}) == len(proposal["items"]):
                advice = proposal
    result = solve(body, advice)
    if result["status"] in ("infeasible", "timeout"):
        db.commit()
        raise HTTPException(409, result)
    row = ScheduleVersion(user_id=body.user_id, parent_id=parent, state="draft",
                          request=body.model_dump(mode="json"), result=result)
    db.add(row)
    db.commit()
    return view(row)


@router.post("/generate", status_code=201)
def generate_schedule(body: ScheduleInput, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    return create(db, body)


@router.get("/versions")
def versions(user_id: int, db: Session = Depends(session)):
    return [view(r) for r in db.scalars(select(ScheduleVersion).where(
        ScheduleVersion.user_id == user_id).order_by(ScheduleVersion.id.desc()))]


@router.get("/active")
def active(user_id: int, db: Session = Depends(session)):
    row = db.scalar(select(ScheduleVersion).where(ScheduleVersion.user_id == user_id,
        ScheduleVersion.state == "approved").order_by(ScheduleVersion.approved_at.desc(), ScheduleVersion.id.desc()))
    return view(row) if row else None


@router.post("/versions/{id}/edit", status_code=201)
def edit(id: int, body: ScheduleEdit, db: Session = Depends(session)):
    parent = version(db, id, body.user_id)
    request = ScheduleInput.model_validate(parent.request)
    try:
        result = describe(request, body.placements, parent.result.get("advice"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    row = ScheduleVersion(user_id=body.user_id, parent_id=id, state="draft",
                          request=parent.request, result=result)
    db.add(row)
    db.commit()
    return view(row)


@router.post("/versions/{id}/approve")
def approve(id: int, body: Decision, db: Session = Depends(session)):
    row = version(db, id, body.user_id)
    if not body.confirmed or row.state != "draft":
        raise HTTPException(409, "Explicit approval of a draft is required")
    if row.result["unplanned"] and not body.acknowledge_unplanned:
        raise HTTPException(409, "Acknowledge unplanned optional tasks before approval")
    request = ScheduleInput.model_validate(row.request)
    placements = [Placement(id=b["id"], start=b["start"]) for b in row.result["blocks"]]
    try:
        describe(request, placements)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    row.state = "approved"
    row.approved_at = datetime.now(timezone.utc)
    from app.activity_audit import log_change
    log_change(db, body.user_id, "user", "planner", "approve", "schedule_versions", row.id,
               "Approved schedule", {"state": "draft"}, {"state": "approved"})
    db.commit()
    return view(row)


@router.post("/versions/{id}/reject")
def reject(id: int, body: Decision, db: Session = Depends(session)):
    row = version(db, id, body.user_id)
    if not body.confirmed or row.state != "draft":
        raise HTTPException(409, "Explicit rejection of a draft is required")
    row.state = "rejected"
    db.commit()
    return view(row)


@router.post("/actuals", status_code=201)
def actual(body: Actual, db: Session = Depends(session)):
    row = version(db, body.version_id, body.user_id)
    if row.state != "approved" or body.item_id not in {b["id"] for b in row.result["blocks"]}:
        raise HTTPException(422, "Actual activity must refer to an approved scheduled item")
    entry = ScheduleActual(**body.model_dump())
    db.add(entry)
    db.flush()
    from app.activity_audit import log_change
    log_change(db, body.user_id, "user", "planner", "create", "schedule_actuals", entry.id,
               "Recorded scheduled activity", None, body.model_dump(mode="json"))
    db.commit()
    return {"id": entry.id}


@router.get("/actuals")
def actuals(user_id: int, db: Session = Depends(session)):
    return [{k: getattr(r, k) for k in ("id", "version_id", "item_id", "actual_minutes", "complete")}
            for r in db.scalars(select(ScheduleActual).where(ScheduleActual.user_id == user_id)
                                .order_by(ScheduleActual.id))]


@router.post("/versions/{id}/replan", status_code=201)
def replan(id: int, body: Replan, db: Session = Depends(session)):
    parent = version(db, id, body.user_id)
    if parent.state != "approved":
        raise HTTPException(409, "Replan from an approved schedule")
    req = ScheduleInput.model_validate(parent.request)
    t = body.from_time
    if t.tzinfo or t.minute % 5 or t.second or t.microsecond or not req.horizon.start <= t < req.horizon.end:
        raise HTTPException(422, "Use a local five-minute time within the horizon")
    latest = {}
    for r in db.scalars(select(ScheduleActual).where(ScheduleActual.user_id == body.user_id,
        ScheduleActual.version_id == id).order_by(ScheduleActual.id)):
        latest[r.item_id] = r
    data = req.model_dump()
    items = []
    for item in data["items"]:
        actual = latest.get(item["id"])
        # Keep fixed commitments unchanged and retain past fixed events for the calendar.
        if not item["fixed_start"] and actual:
            if actual.complete:
                continue
            item["minutes"] = max(5, item["minutes"] - actual.actual_minutes)
        items.append(item)
    if not items:
        raise HTTPException(409, "All flexible tasks are complete")
    availability = [Window(start=max(w.start, t), end=w.end) for w in req.availability if w.end > t]
    if not availability:
        raise HTTPException(409, "No remaining availability in this horizon")
    data["items"] = items
    data["availability"] = [w.model_dump() for w in availability]
    # Past flexible windows cannot be used because all availability starts at from_time.
    try:
        updated = ScheduleInput.model_validate(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return create(db, updated, id)


@router.post("/suggest-input")
def suggest_input(body: SeedRequest, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    try:
        zone = ZoneInfo(body.timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise HTTPException(422, "Unknown time zone") from exc
    start, end = body.horizon.start, body.horizon.end
    if end - start > timedelta(days=14):
        raise HTTPException(422, "Horizon cannot exceed 14 days")
    warnings, items, windows = [], [], []
    day = start.replace(hour=0, minute=0)
    availability = owned_rows(db, "availability", body.user_id)
    while day < end:
        for a in availability:
            if a.weekday != day.weekday() or a.start_minute is None or a.end_minute is None:
                continue
            if not 0 <= a.start_minute < a.end_minute <= 1440 or a.start_minute % 5 or a.end_minute % 5:
                warnings.append(f"Availability {a.id} needs five-minute boundaries")
                continue
            left = max(start, day + timedelta(minutes=a.start_minute))
            right = min(end, day + timedelta(minutes=a.end_minute))
            if left < right:
                windows.append({"start": left.isoformat(), "end": right.isoformat()})
        day += timedelta(days=1)
    def local(d):
        return d.astimezone(zone).replace(tzinfo=None) if d.tzinfo else d
    for c in owned_rows(db, "commitments", body.user_id):
        if not c.starts_at or not c.ends_at:
            warnings.append(f"Commitment {c.id} has no complete time")
            continue
        left, right = local(c.starts_at), local(c.ends_at)
        if right <= start or left >= end:
            continue
        minutes = (right-left).total_seconds()/60
        if left < start or right > end or left.minute % 5 or left.second or minutes % 5 or not 5 <= minutes <= 1440:
            warnings.append(f"Commitment {c.id} needs manual placement")
            continue
        items.append({"id": f"commitment-{c.id}", "title": c.title or "Commitment", "area": "personal",
                      "minutes": int(minutes), "fixed_start": left.isoformat()})
    for t in owned_rows(db, "planning_tasks", body.user_id):
        if t.status in ("complete", "completed", "done", "cancelled"):
            continue
        if not t.duration_minutes or not 1 <= t.duration_minutes <= 1440:
            warnings.append(f"Task {t.id} needs a duration")
            continue
        items.append({"id": f"task-{t.id}", "title": t.title or "Task", "area": "office",
                      "minutes": ceil(t.duration_minutes/5)*5, "deadline": end.isoformat()})
        warnings.append(f"Task {t.id}: review area, duration and deadline")
    for kind in ("academic", "fitness"):
        plan = db.scalar(select(PlanningVersion).where(PlanningVersion.user_id == body.user_id,
            PlanningVersion.kind == kind, PlanningVersion.state == "approved")
            .order_by(PlanningVersion.approved_at.desc(), PlanningVersion.id.desc()))
        if not plan:
            continue
        blocks = plan.proposal.get("blocks" if kind == "academic" else "days", [])
        for n, block in enumerate(blocks):
            day_start = datetime.fromisoformat(block["day"])
            left, right = max(start, day_start), min(end, day_start + timedelta(days=1))
            if left >= right:
                continue
            minutes = block["minutes"] if kind == "academic" else 5 + 3 * sum(
                e["sets"] for e in block["exercises"])
            title = f"Study topic {block['topic_id']} ({block['mode']})" if kind == "academic" else "Workout"
            items.append({"id": f"{kind}-{plan.id}-{n}", "title": title,
                "area": "university" if kind == "academic" else "fitness",
                "minutes": minutes, "windows": [{"start": left.isoformat(), "end": right.isoformat()}]})
        if blocks:
            warnings.append(f"Review imported {kind} durations and windows; workout time is estimated.")
    if len(items) > 60:
        raise HTTPException(422, "More than 60 items; shorten the horizon")
    return {"input": {"user_id": body.user_id, "timezone": body.timezone,
        "horizon": body.horizon.model_dump(mode="json"), "availability": windows, "items": items,
        "daily_flexible_minutes": 360, "movable_fixed_ids": [], "ai_advice": False}, "warnings": warnings}
