"""Analytics endpoints and review proposals."""
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import generate
from app.analytics_metrics import bounds, calculate, zone_for, scheduled_days, planning_events, local_dt
from app.analytics_schemas import ReviewRequest, ReviewEdit, ReviewDecision
from app.crud import session, serialize
from app.models import ReviewProposal, AIUsage, PlanningVersion, ScheduleVersion, MODELS
from app.planning_routes import user_exists, owned_rows
from app.analytics_detail import detail, totals, buckets
from app.analytics_report import report_data, selected_report

router = APIRouter(prefix="/analytics")

@router.get("/insights")
def insights(user_id: int, start: date, end: date, group: Literal["day", "week", "month"] = "day",
             timezone_name: str = "UTC", db: Session = Depends(session)):
    user_exists(db, user_id)
    if end < start or (end-start).days > 365:
        raise HTTPException(422, "Choose an inclusive range of at most 366 days")
    zone = zone_for(timezone_name)
    now = datetime.now(zone).replace(tzinfo=None)
    end_exclusive = end + timedelta(days=1)
    previous_start = start - (end_exclusive-start)
    data = detail(db, user_id, start, end_exclusive, zone, now)
    previous = detail(db, user_id, previous_start, start, zone, now)
    return {"start": str(start), "end": str(end), "today": str(now.date()),
        "totals": totals(data["days"], now.date()), "previous": totals(previous["days"], now.date()),
        "previous_start": str(previous_start), "previous_end": str(start-timedelta(days=1)),
        "buckets": buckets(data["days"], group, now.date()), **{k:v for k,v in data.items() if k != "days"}}

class ReportRequest(ReviewRequest):
    pass

@router.post("/reports", status_code=201)
def create_report(body: ReportRequest, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    zone = zone_for(body.timezone)
    now = datetime.now(zone).replace(tzinfo=None)
    start, _ = bounds(body.week, "week")
    if start > now.date():
        raise HTTPException(422, "A future week has no report yet")
    report = report_data(db, body.user_id, start, zone, now)
    provider = None
    if body.use_ai:
        def validate(result):
            selected_report(report, result.finding_ids, result.suggestion_ids)
        result = generate("analytics_report", "Select and order evidence IDs for a concise weekly report. "
            "Include at least one improvement and setback when present. Select useful recommendation IDs. "
            "Return IDs only. Do not generate new statistics or advice.", {"report_context": report},
            validate_output=validate)
        db.add(AIUsage(task="analytics_report", attempts=result["attempts"]))
        if result["status"] == "proposed":
            report = selected_report(report, result["proposal"]["finding_ids"], result["proposal"]["suggestion_ids"])
            provider = next((a["provider"] for a in reversed(result["attempts"]) if not a["error"]), None)
    metrics = snapshot(db, body.user_id, start, "week", zone)
    metrics["report"] = report
    metrics["review_candidates"] = report["suggestions"]
    row = ReviewProposal(user_id=body.user_id, week_start=start, state="draft", metrics=metrics,
                         suggestions=report["suggestions"], provider=provider)
    db.add(row)
    db.commit()
    return review_view(row)


def snapshot(db, user, anchor, period, zone):
    now = datetime.now(zone).replace(tzinfo=None)
    start, end = bounds(anchor, period)
    return calculate(db, user, start, end, zone, now)


def candidates(m):
    out = []
    def add(id, title, evidence, action):
        out.append({"id": id, "title": title, "evidence": evidence, "action": action})
    s, f, p, c = m["study"], m["fitness"], m["schedule"], m["consistency"]
    if p["missed"]:
        add("missed", "Review missed blocks", f'{p["missed"]} planned blocks ended without completion.',
            "Move unfinished work into available slots or reduce the next plan.")
    if s["minutes"] and not s["practice_sessions"] and not s["practice_records"]:
        add("practice", "Add practice", "Study time was recorded without a practice record.",
            "Consider replacing one study block with practice questions.")
    if s["minutes"] and not s["revision_minutes"]:
        add("revision", "Reserve revision time", "No revision minutes were recorded.",
            "Add a short revision block before the next exam if time permits.")
    if f["missed_sessions"]:
        add("attendance", "Review training frequency", f'{f["missed_sessions"]} training sessions were marked absent.',
            "Consider fewer training days or a more convenient time.")
    if c["elapsed_days"] >= 3 and c["active_days"] < c["elapsed_days"]:
        add("consistency", "Review routine gaps", f'Activity was recorded on {c["active_days"]} of {c["elapsed_days"]} elapsed days.',
            "Check whether rest days or missing logs explain the gaps before adding work.")
    if m["office"]["activity_minutes"] and not m["office"]["learning_minutes"]:
        add("office_learning", "Check learning records", "Office activity was logged without office learning minutes.",
            "If learning is a goal, reserve a small block or record existing learning.")
    return out


def review_view(r):
    return {k: getattr(r, k) for k in ("id", "week_start", "state", "metrics", "suggestions",
                                       "provider", "created_at", "decided_at")}


@router.get("/metrics")
def metrics(user_id: int, anchor: str, period: Literal["week", "month"] = "week",
            timezone_name: str = "UTC", db: Session = Depends(session)):
    from datetime import date
    try:
        d = date.fromisoformat(anchor)
    except ValueError as exc:
        raise HTTPException(422, "Use YYYY-MM-DD for anchor") from exc
    user_exists(db, user_id)
    return snapshot(db, user_id, d, period, zone_for(timezone_name))


@router.post("/reviews", status_code=201)
def create_review(body: ReviewRequest, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    zone = zone_for(body.timezone)
    start, _ = bounds(body.week, "week")
    if start > datetime.now(zone).date():
        raise HTTPException(422, "A future week has no review yet")
    m = snapshot(db, body.user_id, start, "week", zone)
    now = datetime.now(zone).replace(tzinfo=None)
    elapsed = min(7, (now.date() - start).days + 1)
    previous = calculate(db, body.user_id, start - timedelta(days=7),
                         start - timedelta(days=7) + timedelta(days=elapsed), zone, now)
    m["comparison"] = {
        "previous_start": previous["start"], "previous_end_exclusive": previous["end_exclusive"],
        "study_minutes_change": m["study"]["minutes"] - previous["study"]["minutes"],
        "office_minutes_change": m["office"]["activity_minutes"] - previous["office"]["activity_minutes"],
        "attended_sessions_change": m["fitness"]["attended_sessions"] - previous["fitness"]["attended_sessions"],
        "previous_study_minutes": previous["study"]["minutes"]}
    options = candidates(m)
    if m["comparison"]["study_minutes_change"] <= -30 and previous["study"]["minutes"] > 0:
        options.append({"id": "study_change", "title": "Review study time change",
            "evidence": f'{abs(m["comparison"]["study_minutes_change"])} fewer study minutes than the comparable prior week.',
            "action": "Check deadlines and available time before adding a short study block."})
    chosen = [o["id"] for o in options]
    provider = None
    if body.use_ai and options:
        result = generate("review_selection", "Rank and select up to eight useful suggestions from the supplied "
            "candidate IDs. Return only suggestion_ids. Do not generate statistics or new suggestions.",
            {"review": {"metrics": m, "candidates": options}})
        db.add(AIUsage(task="review_selection", attempts=result["attempts"]))
        if result["status"] == "proposed":
            ids = result["proposal"]["suggestion_ids"]
            if ids and len(ids) == len(set(ids)) and set(ids) <= set(chosen):
                chosen = ids
                provider = next((a["provider"] for a in reversed(result["attempts"]) if not a["error"]), None)
    m["review_candidates"] = options
    lookup = {o["id"]: o for o in options}
    row = ReviewProposal(user_id=body.user_id, week_start=start, state="draft", metrics=m,
                         suggestions=[lookup[id] for id in chosen], provider=provider)
    db.add(row)
    db.commit()
    return review_view(row)


def find_review(db, id, user):
    row = db.get(ReviewProposal, id)
    if not row or row.user_id != user:
        raise HTTPException(404, "Review not found")
    return row


@router.get("/reviews")
def reviews(user_id: int, db: Session = Depends(session)):
    return [review_view(r) for r in db.scalars(select(ReviewProposal).where(
        ReviewProposal.user_id == user_id).order_by(ReviewProposal.id.desc()))]


@router.post("/reviews/{id}/edit")
def edit_review(id: int, body: ReviewEdit, db: Session = Depends(session)):
    row = find_review(db, id, body.user_id)
    if row.state != "draft":
        raise HTTPException(409, "Only drafts can be edited")
    options = {o["id"]: o for o in row.metrics["review_candidates"]}
    if len(set(body.suggestion_ids)) != len(body.suggestion_ids) or not set(body.suggestion_ids) <= options.keys():
        raise HTTPException(422, "Select only available suggestions")
    row.suggestions = [options[id] for id in body.suggestion_ids]
    db.commit()
    return review_view(row)


@router.post("/reviews/{id}/{decision}")
def decide(id: int, decision: Literal["approve", "reject"], body: ReviewDecision, db: Session = Depends(session)):
    row = find_review(db, id, body.user_id)
    if not body.confirmed or row.state != "draft":
        raise HTTPException(409, "Explicit decision on a draft is required")
    if decision == "approve" and not row.suggestions:
        raise HTTPException(422, "There are no suggestions to approve")
    row.state = "approved" if decision == "approve" else "rejected"
    row.decided_at = datetime.now(timezone.utc)
    from app.activity_audit import log_change
    log_change(db, body.user_id, "user", "analytics", decision, "review_proposals", row.id,
               f"{decision.title()} weekly review", {"state": "draft"}, {"state": row.state})
    db.commit()
    return review_view(row)


@router.get("/dashboard")
def dashboard(user_id: int, timezone_name: str = "UTC", db: Session = Depends(session)):
    user_exists(db, user_id)
    zone = zone_for(timezone_name)
    now = datetime.now(zone).replace(tzinfo=None)
    today = now.date()
    office = [serialize(r) for r in owned_rows(db, "office_tasks", user_id)
              if (r.status or "").lower() not in ("done", "complete", "completed", "cancelled")]
    exams = [serialize(r) for r in owned_rows(db, "exams", user_id)
             if r.exam_date and today <= r.exam_date < today + timedelta(days=30)]
    exams.sort(key=lambda r: r["exam_date"])
    progress = planning_events(db, user_id, "academic")
    latest = {e["topic_id"]: e for e in sorted(progress, key=lambda e: e["day"]) if e["day"] <= str(today)}
    subjects = {r.id: r.name for r in owned_rows(db, "subjects", user_id)}
    topics = owned_rows(db, "topics", user_id)
    exam_dates = {}
    for exam in exams:
        exam_dates.setdefault(exam["subject_id"], exam["exam_date"])
    priorities = []
    for t in topics:
        p = latest.get(t.id, {})
        if p.get("status") == "complete":
            continue
        priorities.append({"id": t.id, "name": t.name, "subject": subjects.get(t.subject_id),
            "exam_date": exam_dates.get(t.subject_id), "difficulty": p.get("difficulty"),
            "confidence": p.get("confidence"), "status": p.get("status", "not_started")})
    priorities.sort(key=lambda p: (p["exam_date"] or "9999", -(p["difficulty"] or 0), p["confidence"] or 6))
    workouts = []
    plan = db.scalar(select(PlanningVersion).where(PlanningVersion.user_id == user_id,
        PlanningVersion.kind == "fitness", PlanningVersion.state == "approved")
        .order_by(PlanningVersion.approved_at.desc(), PlanningVersion.id.desc()))
    if plan:
        workouts = [d for d in plan.proposal["days"] if str(today) <= d["day"] < str(today + timedelta(days=7))]
    pending = [{"id": r.id, "kind": "weekly review", "title": f"Week of {r.week_start}", "href": "/analytics"}
        for r in db.scalars(select(ReviewProposal).where(ReviewProposal.user_id == user_id,
            ReviewProposal.state == "draft").order_by(ReviewProposal.id.desc()))]
    pending += [{"id": r.id, "kind": r.kind, "title": f"{r.kind.title()} plan draft", "href": "/university" if r.kind == "academic" else "/fitness"}
        for r in db.scalars(select(PlanningVersion).where(PlanningVersion.user_id == user_id,
            PlanningVersion.state == "draft").order_by(PlanningVersion.id.desc()))]
    pending += [{"id": r.id, "kind": "schedule", "title": "Schedule draft", "href": "/planner"}
        for r in db.scalars(select(ScheduleVersion).where(ScheduleVersion.user_id == user_id,
            ScheduleVersion.state == "draft").order_by(ScheduleVersion.id.desc()))]
    pending += [{"id": r["id"], "kind": "unreviewed recommendation",
                 "title": (r["content"] or "Recommendation")[:100], "href": "/analytics"}
                for r in recommendations(user_id, db)]
    return {"today": str(today), "schedule": scheduled_days(db, user_id, today, today+timedelta(days=1), zone, now),
            "office_tasks": office[:12], "study_priorities": priorities[:12], "exams": exams[:12],
            "workouts": workouts, "pending": pending,
            "today_metrics": calculate(db, user_id, today, today+timedelta(days=1), zone, now)}

@router.get("/trend")
def trend(user_id: int, anchor: str, period: Literal["week", "month"] = "week",
          timezone_name: str = "UTC", db: Session = Depends(session)):
    from datetime import date
    try:
        current, _ = bounds(date.fromisoformat(anchor), period)
    except ValueError as exc:
        raise HTTPException(422, "Use YYYY-MM-DD for anchor") from exc
    user_exists(db, user_id)
    zone = zone_for(timezone_name)
    points = []
    for _ in range(6):
        m = snapshot(db, user_id, current, period, zone)
        points.append({"start": m["start"], "study_minutes": m["study"]["minutes"],
            "office_minutes": m["office"]["activity_minutes"], "volume_kg": m["fitness"]["volume_kg"],
            "completed": m["schedule"]["completed"], "missed": m["schedule"]["missed"],
            "consistency": m["consistency"]["rate"]})
        current, _ = bounds(current - timedelta(days=1), period)
    return list(reversed(points))


@router.get("/recommendations")
def recommendations(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    reviewed = {r.recommendation_id for r in owned_rows(db, "feedback", user_id)}
    return [serialize(r) for r in owned_rows(db, "recommendations", user_id) if r.id not in reviewed]
