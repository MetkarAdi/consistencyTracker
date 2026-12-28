"""Generate, review and activate immutable planning versions."""
from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import generate
from app.crud import session, serialize
from app.models import MODELS, PlanningVersion, PlanningEvent, AIUsage
from app.planning_schemas import (PlanRequest, EditRequest, ApprovalRequest, StudyDraft,
    FitnessDraft, StudyLimits, FitnessLimits, LearningEvent, TrainingEvent)

router = APIRouter(prefix="/planning")


def user_exists(db, user_id):
    if not db.get(MODELS["users"], user_id):
        raise HTTPException(404, "Workspace user not found")


def owned_rows(db, table, user_id):
    model = MODELS[table]
    return list(db.scalars(select(model).where(model.user_id == user_id, model.archived_at.is_(None))))


def owned_version(db, version_id, user_id):
    row = db.get(PlanningVersion, version_id)
    if not row or row.user_id != user_id:
        raise HTTPException(404, "Plan version not found")
    return row


def events(db, user_id, kind):
    return [row.payload for row in db.scalars(select(PlanningEvent).where(
        PlanningEvent.user_id == user_id, PlanningEvent.kind == kind).order_by(PlanningEvent.id))]


def context(db, user_id, kind):
    if kind == "academic":
        return jsonable_encoder({"subjects": [serialize(r) for r in owned_rows(db, "subjects", user_id)],
            "topics": [serialize(r) for r in owned_rows(db, "topics", user_id)],
            "exams": [serialize(r) for r in owned_rows(db, "exams", user_id)],
            "study_sessions": [serialize(r) for r in owned_rows(db, "study_sessions", user_id)],
            "practice_records": [serialize(r) for r in owned_rows(db, "practice_records", user_id)],
            "progress": events(db, user_id, "academic")})
    return jsonable_encoder({"exercises": [serialize(r) for r in owned_rows(db, "exercises", user_id)],
        "equipment": [serialize(r) for r in owned_rows(db, "equipment", user_id)],
        "profiles": [serialize(r) for r in owned_rows(db, "fitness_profiles", user_id)],
        "restrictions": [serialize(r) for r in owned_rows(db, "restrictions", user_id) if r.active],
        "workouts": [serialize(r) for r in owned_rows(db, "workouts", user_id)],
        "workout_sets": [serialize(r) for r in owned_rows(db, "workout_sets", user_id)],
        "metrics": [serialize(r) for r in owned_rows(db, "fitness_metrics", user_id)],
        "history": events(db, user_id, "fitness")})


def validate(kind, proposal, limits, ctx):
    try:
        if kind == "academic":
            draft = StudyDraft.model_validate(proposal)
            limits = StudyLimits.model_validate(limits)
            topics = {r["id"]: r for r in ctx["topics"]}
            exams = {}
            first_day = min(limits.minutes_by_day)
            for exam in ctx["exams"]:
                if exam["exam_date"]:
                    day = date.fromisoformat(exam["exam_date"][:10])
                    if day >= first_day:
                        exams[exam["subject_id"]] = min(day, exams.get(exam["subject_id"], day))
            totals = {}
            for block in draft.blocks:
                if block.topic_id not in topics or block.day not in limits.minutes_by_day:
                    raise ValueError("Unknown topic or unavailable day")
                deadline = exams.get(topics[block.topic_id]["subject_id"])
                if deadline and block.day >= deadline:
                    raise ValueError("Study blocks must precede the subject exam")
                totals[block.day] = totals.get(block.day, 0) + block.minutes
                if totals[block.day] > limits.minutes_by_day[block.day]:
                    raise ValueError("Study time exceeds daily availability")
        else:
            draft = FitnessDraft.model_validate(proposal)
            limits = FitnessLimits.model_validate(limits)
            exercises = {r["id"] for r in ctx["exercises"]}
            allowed = set(limits.allowed_exercise_ids)
            if not allowed <= exercises:
                raise ValueError("Allowed exercises must belong to this workspace user")
            if ctx["restrictions"] and not limits.restrictions_reviewed:
                raise ValueError("Review restrictions and permitted exercises before planning")
            days = sorted(d.day for d in draft.days)
            if len(set(days)) != len(days) or not set(days) <= set(limits.days):
                raise ValueError("Training days must be distinct requested days")
            if any((b-a).days < 2 for a, b in zip(days, days[1:])):
                raise ValueError("Allow at least one rest day between training days")
            for day in draft.days:
                ids = [e.exercise_id for e in day.exercises]
                if len(ids) != len(set(ids)) or not set(ids) <= allowed:
                    raise ValueError("Use distinct, explicitly permitted exercises")
                sets = sum(e.sets for e in day.exercises)
                cap = 12 if limits.experience == "beginner" else 18
                if sets > cap or 5 + sets * 3 > limits.max_minutes:
                    raise ValueError("Workout exceeds conservative volume or time limits")
                if limits.experience == "beginner" and any(e.target_rpe > 7 or e.sets > 3 for e in day.exercises):
                    raise ValueError("Beginner workouts must stay at RPE 7 or below and 3 sets per exercise")
                for exercise in day.exercises:
                    prior = [(h, s) for h in ctx["history"] if h["attended"] and h["day"] < day.day.isoformat()
                             for s in h["sets"] if s["exercise_id"] == exercise.exercise_id]
                    if not prior:
                        if exercise.load_kg:
                            raise ValueError("External loads require recorded performance")
                        continue
                    latest_day = max(h["day"] for h, _ in prior)
                    latest = [(h, s) for h, s in prior if h["day"] == latest_day]
                    max_load = max((s["load_kg"] or 0) for _, s in latest)
                    # Permit only a small increase after two well-tolerated recorded sessions.
                    prior_days = sorted({h["day"] for h, _ in prior}, reverse=True)
                    ready = len(prior_days) >= 2 and max_load > 0
                    if ready:
                        for prior_day in prior_days[:2]:
                            sets = [(h, s) for h, s in prior if h["day"] == prior_day]
                            if any(s["rpe"] is None or s["rpe"] > 7 or not h["recovery"]
                                   or h["recovery"] < 3 or not s["reps"]
                                   or (s["load_kg"] or 0) != max_load for h, s in sets):
                                ready = False
                    ceiling = max_load + min(1, max_load * 0.025) if ready else max_load
                    if (exercise.load_kg or 0) > ceiling:
                        raise ValueError("Proposed load exceeds the conservative progression limit")
                    if any((s["rpe"] or 0) >= 8 or (h["recovery"] or 5) <= 2 for h, s in latest):
                        if (exercise.load_kg or 0) >= max_load and max_load > 0:
                            raise ValueError("High exertion or poor recovery requires reduced load")
                        if exercise.sets >= len(latest) or exercise.reps >= max(s["reps"] for _, s in latest):
                            raise ValueError("High exertion or poor recovery requires reduced volume")
        return draft.model_dump(mode="json")
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, str(exc)) from exc


def view(row):
    return {k: getattr(row, k) for k in ("id", "user_id", "parent_id", "kind", "state", "limits", "proposal", "created_at", "approved_at")}


@router.post("/generate", status_code=201)
def generate_plan(body: PlanRequest, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    limits = body.study if body.kind == "academic" else body.fitness
    if limits is None:
        raise HTTPException(422, "Planning limits are required")
    if body.parent_id:
        parent = owned_version(db, body.parent_id, body.user_id)
        if parent.kind != body.kind:
            raise HTTPException(422, "Parent plan kind differs")
    ctx = context(db, body.user_id, body.kind)
    if body.kind == "academic" and not ctx["topics"]:
        raise HTTPException(422, "Add academic topics first")
    raw_limits = limits.model_dump(mode="json")
    instruction = (
        "Create a realistic study plan using topic difficulty, confidence, learning, practice and revision "
        "history, exam deadlines and availability. Use only supplied topic IDs. Balance the four modes "
        "where appropriate. Explain decisions. Do not schedule beyond provided dates."
        if body.kind == "academic" else
        "Create conservative workouts using goals, experience, preferences, equipment, restrictions and "
        "performance/recovery history. Use only allowed exercise IDs. Avoid painful or contraindicated "
        "movements. Increase load only after two well-tolerated sessions, by at most 2.5% or 1 kg. Allow rest days. "
        "Use unloaded work when load history is absent. Explain adaptations and uncertainty."
    )
    task = "academic_study" if body.kind == "academic" else "fitness_training"
    planning = {"data": ctx, "limits": raw_limits}
    if body.parent_id:
        planning["previous_proposal"] = parent.proposal
        planning["previous_limits"] = parent.limits
    result = generate(task, instruction, {"planning": planning})
    db.add(AIUsage(task=task, attempts=result["attempts"]))
    db.commit()
    if result["status"] != "proposed":
        raise HTTPException(503, "AI providers did not produce a valid proposal")
    proposal = validate(body.kind, result["proposal"], raw_limits, ctx)
    row = PlanningVersion(user_id=body.user_id, parent_id=body.parent_id, kind=body.kind,
                          state="draft", limits=raw_limits, proposal=proposal)
    db.add(row)
    db.commit()
    return view(row)


@router.get("/versions")
def list_versions(user_id: int, kind: str | None = None, db: Session = Depends(session)):
    query = select(PlanningVersion).where(PlanningVersion.user_id == user_id)
    if kind:
        query = query.where(PlanningVersion.kind == kind)
    return [view(row) for row in db.scalars(query.order_by(PlanningVersion.id.desc()))]


@router.get("/active/{kind}")
def active(kind: str, user_id: int, db: Session = Depends(session)):
    row = db.scalar(select(PlanningVersion).where(PlanningVersion.user_id == user_id,
        PlanningVersion.kind == kind, PlanningVersion.state == "approved").order_by(PlanningVersion.approved_at.desc(), PlanningVersion.id.desc()))
    return view(row) if row else None


@router.post("/versions/{version_id}/edit", status_code=201)
def edit(version_id: int, body: EditRequest, db: Session = Depends(session)):
    parent = owned_version(db, version_id, body.user_id)
    proposal = validate(parent.kind, body.proposal, parent.limits, context(db, body.user_id, parent.kind))
    row = PlanningVersion(user_id=body.user_id, parent_id=parent.id, kind=parent.kind,
                          state="draft", limits=parent.limits, proposal=proposal)
    db.add(row)
    db.commit()
    return view(row)


@router.post("/versions/{version_id}/approve")
def approve(version_id: int, body: ApprovalRequest, db: Session = Depends(session)):
    row = owned_version(db, version_id, body.user_id)
    if not body.approved or row.state != "draft":
        raise HTTPException(409, "Explicit approval of a draft is required")
    validate(row.kind, row.proposal, row.limits, context(db, body.user_id, row.kind))
    row.state = "approved"
    row.approved_at = datetime.now(timezone.utc)
    from app.activity_audit import log_change
    log_change(db, body.user_id, "user", "planning", "approve", "planning_versions", row.id,
               f"Approved {row.kind} plan", {"state": "draft"}, {"state": "approved"})
    db.commit()
    return view(row)


@router.post("/events/academic", status_code=201)
def academic_event(body: LearningEvent, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    if body.topic_id not in {r.id for r in owned_rows(db, "topics", body.user_id)}:
        raise HTTPException(404, "Topic not found")
    row = PlanningEvent(user_id=body.user_id, kind="academic", payload=body.model_dump(mode="json"))
    db.add(row)
    db.flush()
    from app.activity_audit import log_change
    log_change(db, body.user_id, "user", "planning", "create", "planning_events", row.id,
               "Recorded academic progress", None, row.payload)
    db.commit()
    return {"id": row.id}


@router.post("/events/fitness", status_code=201)
def fitness_event(body: TrainingEvent, db: Session = Depends(session)):
    user_exists(db, body.user_id)
    ids = {r.id for r in owned_rows(db, "exercises", body.user_id)}
    if any(s.exercise_id not in ids for s in body.sets) or (not body.attended and body.sets):
        raise HTTPException(422, "Invalid exercise results")
    pairs = [(s.exercise_id, s.set_number) for s in body.sets]
    if len(set(pairs)) != len(pairs):
        raise HTTPException(422, "Duplicate set numbers")
    row = PlanningEvent(user_id=body.user_id, kind="fitness", payload=body.model_dump(mode="json"))
    db.add(row)
    db.flush()
    from app.activity_audit import log_change
    log_change(db, body.user_id, "user", "planning", "create", "planning_events", row.id,
               "Recorded fitness progress", None, row.payload)
    db.commit()
    return {"id": row.id}


@router.get("/events/{kind}")
def list_events(kind: str, user_id: int, db: Session = Depends(session)):
    if kind not in ("academic", "fitness"):
        raise HTTPException(404, "Unknown event kind")
    return events(db, user_id, kind)
