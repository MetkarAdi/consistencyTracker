"""Opt-in progression, with deterministic scoring and reviewable AI challenges."""
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app.crud import session
from app.models import MODELS, ProgressProfile, WeeklyChallengeSet, AIUsage
from app.planning_routes import user_exists
from app.automation import UTC
from app.progression import AREAS, monday, eligible, refresh, summarize
from app.ai import generate

router = APIRouter(prefix="/progression")
Area = Literal["academic", "fitness", "office"]

class Settings(BaseModel):
    user_id: int
    enabled: bool
    timezone: str = "UTC"

    @field_validator("timezone")
    @classmethod
    def zone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown timezone") from exc
        return value

class Request(BaseModel):
    user_id: int

class Accept(Request):
    area: Area
    confirmed: bool = False

def lock_user(db, user):
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    user_exists(db, user)
    db.execute(select(MODELS["users"]).where(MODELS["users"].id == user).with_for_update())

def profile_for(db, user):
    return db.get(ProgressProfile, user)

def active_profile(db, user):
    lock_user(db, user)
    p = profile_for(db, user)
    if not p or not p.enabled:
        raise HTTPException(409, "Enable progression first")
    return p

def profile_view(p):
    return {"enabled": bool(p and p.enabled), "timezone": p.timezone if p else None,
            "timezone_locked": bool(p and p.periods)}

@router.get("/settings")
def get_settings(user_id: int, db: Session = Depends(session)):
    user_exists(db, user_id)
    return profile_view(profile_for(db, user_id))

@router.put("/settings")
def update_settings(body: Settings, db: Session = Depends(session)):
    lock_user(db, body.user_id)
    p = profile_for(db, body.user_id)
    if not p:
        p = ProgressProfile(user_id=body.user_id, enabled=False, timezone=body.timezone, periods=[])
        db.add(p)
    if p.periods and p.timezone != body.timezone:
        raise HTTPException(409, "Timezone is fixed after progression starts")
    p.timezone = body.timezone
    today = datetime.now(ZoneInfo(p.timezone)).date().isoformat()
    periods = [dict(x) for x in p.periods]
    if body.enabled and not p.enabled:
        if periods and periods[-1].get("end") == today:
            periods[-1]["end"] = None
        else:
            periods.append({"start": today, "end": None})
    elif not body.enabled and p.enabled and periods:
        periods[-1]["end"] = today
    p.enabled, p.periods = body.enabled, periods
    db.commit()
    return profile_view(p)

def challenge_view(batch, daily, p, today):
    if not batch:
        return None
    items = []
    for ch in batch.challenges:
        accepted = batch.accepted.get(ch["area"])
        start = max(batch.week, date.fromisoformat(accepted)) if accepted else today
        amount = sum(v for d,v in daily[ch["area"]].items() if start <= d < batch.week+timedelta(days=7)
                     and d <= today and eligible(p, d)) if accepted else 0
        items.append({**ch, "accepted": bool(accepted), "progress": amount, "complete": amount >= ch["target"]})
    return {"week": str(batch.week), "provider": batch.provider, "challenges": items}

@router.post("/refresh")
def refresh_progress(body: Request, db: Session = Depends(session)):
    lock_user(db, body.user_id)
    p = profile_for(db, body.user_id)
    if not p or not p.enabled:
        return {"enabled": False}
    daily, loads, desired, today = refresh(db, body.user_id, p, datetime.now(UTC))
    batch = db.scalar(select(WeeklyChallengeSet).where(WeeklyChallengeSet.user_id == body.user_id,
        WeeklyChallengeSet.week == monday(today)))
    result = {"enabled": True, **summarize(p, daily, loads, desired, today),
              "weekly": challenge_view(batch, daily, p, today)}
    db.commit()
    return result

def limits(daily, today):
    start = monday(today) - timedelta(days=7)
    end = monday(today)
    previous = {a: sum(v for d,v in daily[a].items() if start <= d < end) for a in AREAS}
    bounds = {"academic": (20, min(240, max(60, previous["academic"] + 30))),
              "office": (20, min(180, max(60, previous["office"] + 30))),
              "fitness": (1, min(4, max(1, previous["fitness"] + 1)))}
    return previous, bounds

def validate_suggestions(result, bounds):
    if {c.area for c in result.challenges} != set(AREAS):
        raise ValueError("One challenge per area is required")
    if any(not bounds[c.area][0] <= c.target <= bounds[c.area][1] for c in result.challenges):
        raise ValueError("Challenge target exceeds the permitted range")

@router.post("/challenges/generate")
def generate_challenges(body: Request, db: Session = Depends(session)):
    p = active_profile(db, body.user_id)
    today = datetime.now(ZoneInfo(p.timezone)).date()
    week = monday(today)
    existing = db.scalar(select(WeeklyChallengeSet).where(WeeklyChallengeSet.user_id == body.user_id,
        WeeklyChallengeSet.week == week))
    if existing:
        raise HTTPException(409, "This week's challenges already exist")
    daily, _, _, _ = refresh(db, body.user_id, p, datetime.now(UTC))
    # Only send aggregates from opted-in dates to the provider.
    daily = {a: {d:v for d,v in daily[a].items() if eligible(p, d)} for a in AREAS}
    previous, bounds = limits(daily, today)
    db.commit()
    context = {"previous_week": previous, "target_bounds": bounds,
               "units": {"academic": "minutes", "office": "professional learning minutes", "fitness": "training days"}}
    response = generate("weekly_challenges", "Suggest one achievable challenge per area. Targets must be within "
        "the supplied bounds. Use the specified units. Keep fitness recovery in mind. Do not prescribe exercise "
        "intensity, weight, extra sessions beyond the target, or schedule changes. Give short titles and descriptions "
        "without repeating numeric targets in the text.",
        {"challenge_context": context}, validate_output=lambda result: validate_suggestions(result, bounds))
    if response["status"] == "proposed":
        challenges = response["proposal"]["challenges"]
        provider = next((a["provider"] for a in reversed(response["attempts"]) if not a["error"]), "AI")
    else:
        provider = "rule-based"
        titles = {"academic": "Focused study", "fitness": "Training consistency", "office": "Professional learning"}
        challenges = [{"area": a, "title": titles[a], "target": max(bounds[a][0], min(bounds[a][1],
            previous[a] + (1 if a == "fitness" else 20))),
            "description": "Record the target " + ("training days" if a == "fitness" else "minutes of learning") + " this week."}
            for a in AREAS]
    p = active_profile(db, body.user_id)
    if monday(datetime.now(ZoneInfo(p.timezone)).date()) != week:
        raise HTTPException(409, "Week changed. Generate challenges again.")
    if db.scalar(select(WeeklyChallengeSet.id).where(WeeklyChallengeSet.user_id == body.user_id,
                                                     WeeklyChallengeSet.week == week)):
        raise HTTPException(409, "This week's challenges already exist")
    db.add(AIUsage(task="weekly_challenges", attempts=response["attempts"]))
    db.add(WeeklyChallengeSet(user_id=body.user_id, week=week, provider=provider, challenges=challenges, accepted={}))
    db.commit()
    return {"provider": provider, "challenges": challenges}

@router.post("/challenges/accept")
def accept_challenge(body: Accept, db: Session = Depends(session)):
    p = active_profile(db, body.user_id)
    today = datetime.now(ZoneInfo(p.timezone)).date()
    batch = db.scalar(select(WeeklyChallengeSet).where(WeeklyChallengeSet.user_id == body.user_id,
        WeeklyChallengeSet.week == monday(today)))
    if not body.confirmed or not batch or body.area not in {c["area"] for c in batch.challenges}:
        raise HTTPException(409, "Confirm an available challenge first")
    batch.accepted = {**batch.accepted, body.area: batch.accepted.get(body.area, str(today))}
    db.commit()
    return {"accepted": True}
