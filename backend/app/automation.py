"""Deterministic monitoring and durable, leased automation execution."""
from datetime import datetime, date, time, timedelta, timezone
from hashlib import sha256
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update
from app.models import (Automation, AutomationRun, AutomationNotice, MODELS, PersonalGoal,
                        ScheduleVersion, ScheduleActual, SyncEntity)
from app.analytics_metrics import calculate, scheduled_days, local_dt
from app.analytics_routes import candidates
from app.personal_context import goal_view, fingerprint

UTC = timezone.utc
KINDS = ("morning", "evening", "weekly", "monitor")
CHECKS = ("deadlines", "conflicts", "subjects", "workouts", "goals", "workload")

class AutomationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timezone: str = "UTC"
    hour: int = Field(default=8, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    weekday: int = Field(default=6, ge=0, le=6)
    interval_minutes: int = Field(default=60, ge=15, le=1440)
    checks: list[str] = Field(default_factory=lambda: list(CHECKS))
    deadline_days: int = Field(default=3, ge=1, le=30)
    neglect_days: int = Field(default=7, ge=1, le=60)
    stall_days: int = Field(default=14, ge=1, le=90)
    workload_minutes: int = Field(default=360, ge=30, le=1440)

    @field_validator("timezone")
    @classmethod
    def valid_zone(cls, v):
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown timezone") from exc
        return v

    @field_validator("checks")
    @classmethod
    def valid_checks(cls, v):
        if not set(v) <= set(CHECKS) or len(v) != len(set(v)):
            raise ValueError("Unknown or duplicate checks")
        return v

def utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

def next_time(kind, config, after):
    after = utc(after)
    if kind == "monitor":
        return after + timedelta(minutes=config.interval_minutes)
    zone = ZoneInfo(config.timezone)
    day = after.astimezone(zone).date()
    for offset in range(9):
        d = day + timedelta(days=offset)
        if kind == "weekly" and d.weekday() != config.weekday:
            continue
        wall = datetime.combine(d, time(config.hour, config.minute))
        # Advance through nonexistent local minutes during a spring clock change.
        for minute in range(181):
            candidate = (wall + timedelta(minutes=minute)).replace(tzinfo=zone, fold=0)
            instant = candidate.astimezone(UTC)
            if instant.astimezone(zone).replace(tzinfo=None) == candidate.replace(tzinfo=None):
                break
        if instant > after:
            return instant
    raise ValueError("Could not determine next run")

def rows(db, table, user):
    model = MODELS[table]
    return list(db.scalars(select(model).where(model.user_id == user, model.archived_at.is_(None))))

def ended(status):
    return (status or "").lower() in ("done", "complete", "completed", "cancelled", "canceled")

def detect(db, job, now):
    """Return evidence-backed notices and updated observation state. No domain writes."""
    cfg = AutomationConfig.model_validate(job.config)
    zone = ZoneInfo(cfg.timezone)
    local = utc(now).astimezone(zone).replace(tzinfo=None)
    today = local.date()
    user = job.user_id
    output = []
    state = dict(job.state or {})

    def add(key, title, explanation, evidence, recommendation=None, task=None):
        proposal = {"title": task[:160], "duration_minutes": 15, "status": "open"} if task else None
        output.append({"fingerprint": sha256((job.permission + ":" + key).encode()).hexdigest(), "title": title[:160],
            "explanation": explanation, "evidence": evidence,
            "recommendation": recommendation if job.permission != "observe" else None,
            "proposal": proposal if job.permission == "execute" else None})

    tasks = rows(db, "planning_tasks", user)
    office = rows(db, "office_tasks", user)
    commitments = rows(db, "commitments", user)
    exams = rows(db, "exams", user)
    blocks = scheduled_days(db, user, today, today + timedelta(days=cfg.deadline_days + 1), zone, local)
    if job.kind in ("morning", "evening", "weekly"):
        if job.kind == "weekly":
            start = today - timedelta(days=6)
            metrics = calculate(db, user, start, today + timedelta(days=1), zone, local)
            suggestions = candidates(metrics)
            previous = calculate(db, user, start-timedelta(days=7), start, zone, local)
            delta = metrics["study"]["minutes"] - previous["study"]["minutes"]
            metrics["study_minutes_change"] = delta
            if delta <= -30 and previous["study"]["minutes"] > 0:
                suggestions.append({"id": "study_change", "title": "Review study time",
                    "evidence": f"{abs(delta)} fewer study minutes than the previous seven days.",
                    "action": "Check whether your study plan still fits your available time."})
            add("weekly:" + str(today), "Weekly progress review",
                "Your recorded activity over the last seven days.",
                {"metrics": metrics, **({"suggestions": suggestions} if job.permission != "observe" else {})},
                suggestions[0]["action"] if suggestions else "Review your progress and upcoming priorities.",
                "Review weekly progress")
        else:
            day_blocks = [b for b in blocks if b["start"][:10] == str(today)]
            open_tasks = [{"id": t.id, "title": t.title, "minutes": t.duration_minutes}
                          for t in tasks if not ended(t.status)]
            due = [{"title": e.title, "date": str(e.exam_date)} for e in exams
                   if e.exam_date and today <= e.exam_date <= today + timedelta(days=cfg.deadline_days)]
            add(job.kind + ":" + str(today), "Morning briefing" if job.kind == "morning" else "Evening check-in",
                "Review today's recorded schedule and open work." if job.kind == "morning" else
                "Check today's completed and unlogged schedule blocks.",
                {"date": str(today), "blocks": day_blocks, "open_tasks": open_tasks[:20], "upcoming_exams": due},
                "Review the remaining tasks and adjust tomorrow if needed." if job.kind == "evening" else
                "Review today's priorities and protect time for breaks.", "Review today's priorities")
        return output, state

    checks = set(cfg.checks)
    if "deadlines" in checks:
        for e in exams:
            if e.exam_date and today <= e.exam_date <= today + timedelta(days=cfg.deadline_days):
                add(f"exam:{e.id}:{e.exam_date}", "Exam approaching", "An exam is within your deadline window.",
                    {"exam_id": e.id, "title": e.title, "date": str(e.exam_date)},
                    "Check revision coverage and reserve time if needed.", "Review exam: " + str(e.title))
        for g in db.scalars(select(PersonalGoal).where(PersonalGoal.user_id == user,
            PersonalGoal.status == "active", PersonalGoal.deadline.is_not(None))):
            if g.deadline <= today + timedelta(days=cfg.deadline_days):
                add(f"goal-due:{g.id}:{g.deadline}", "Goal deadline needs attention",
                    "An active goal is due soon or overdue.", {"goal": g.objective, "deadline": str(g.deadline),
                    "progress": goal_view(db, g)["progress"]["percent"]},
                    "Review the remaining milestones and deadline.", "Review goal: " + g.objective)
        for c in commitments:
            if c.starts_at:
                at = local_dt(c.starts_at, zone)
                if local <= at <= local + timedelta(days=cfg.deadline_days):
                    add(f"commitment:{c.id}:{at.isoformat()}", "Upcoming commitment",
                        "A commitment is approaching.", {"title": c.title, "starts_at": at.isoformat()},
                        "Check preparation and travel time.", "Prepare for " + (c.title or "commitment"))
        version = db.scalar(select(ScheduleVersion).where(ScheduleVersion.user_id == user,
            ScheduleVersion.state == "approved").order_by(ScheduleVersion.approved_at.desc(), ScheduleVersion.id.desc()).limit(1))
        if version:
            for item in version.request.get("items", []):
                if not item.get("deadline") or item.get("area") == "rest":
                    continue
                deadline = datetime.fromisoformat(item["deadline"]).replace(tzinfo=ZoneInfo(version.request["timezone"]))
                at = local_dt(deadline, zone)
                completed = db.scalar(select(ScheduleActual).where(ScheduleActual.user_id == user,
                    ScheduleActual.version_id == version.id, ScheduleActual.item_id == item["id"])
                    .order_by(ScheduleActual.id.desc()).limit(1))
                if at <= local + timedelta(days=cfg.deadline_days) and not (completed and completed.complete):
                    add(f"item-due:{version.id}:{item['id']}:{at.isoformat()}", "Scheduled deadline needs attention",
                        "An unfinished item has a deadline within the monitoring window.",
                        {"title": item["title"], "deadline": at.isoformat()},
                        "Review the remaining work and its scheduled time.", "Review deadline: " + item["title"])
    if "conflicts" in checks:
        intervals = []
        for c in commitments:
            if c.starts_at and c.ends_at:
                a, b = local_dt(c.starts_at, zone), local_dt(c.ends_at, zone)
                if b > local and a.date() <= today + timedelta(days=cfg.deadline_days):
                    intervals.append((a, b, "commitment:" + str(c.id), c.title))
        for b in blocks:
            if b["area"] != "rest" and b["state"] == "pending":
                intervals.append((datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"]),
                                  "block:" + b["id"], b["title"]))
        intervals.sort(key=lambda x: x[0])
        for i, (a, b, id, title) in enumerate(intervals):
            for c, d, other, label in intervals[i+1:]:
                if c >= b:
                    break
                if a == c and b == d and title and label and title.casefold().strip() == label.casefold().strip() and id.startswith("commitment:") != other.startswith("commitment:"):
                    continue  # A fixed commitment may also appear in the approved schedule.
                key = ":".join(sorted((id, other))) + ":" + max(a, c).isoformat()
                add("conflict:" + key, "Schedule conflict", "Two upcoming entries overlap.",
                    {"entries": [title, label], "overlap_start": max(a, c).isoformat(),
                     "overlap_end": min(b, d).isoformat()}, "Review both entries before changing either.", "Review schedule conflict")
    if "subjects" in checks:
        subjects, topics = rows(db, "subjects", user), rows(db, "topics", user)
        topic_subject = {t.id: t.subject_id for t in topics}
        from app.analytics_metrics import planning_events
        dates = {}
        for e in planning_events(db, user, "academic"):
            sid = topic_subject.get(e["topic_id"])
            if sid and e["minutes"] > 0 and e["day"] <= str(today):
                dates[sid] = max(dates.get(sid, ""), e["day"])
        for s in rows(db, "study_sessions", user):
            sid = topic_subject.get(s.topic_id)
            if sid and s.started_at and s.minutes and s.minutes > 0:
                d = local_dt(s.started_at, zone).date()
                if d <= today:
                    dates[sid] = max(dates.get(sid, ""), str(d))
        for r in db.scalars(select(SyncEntity).where(SyncEntity.user_id == user, SyncEntity.kind == "activity")):
            e = r.payload
            sid = topic_subject.get(e.get("topic_id"))
            if sid and e.get("area") == "university" and e.get("day", "") <= str(today):
                dates[sid] = max(dates.get(sid, ""), e["day"])
        for s in subjects:
            created = local_dt(s.created_at, zone).date()
            last = date.fromisoformat(dates[s.id]) if s.id in dates else created
            if (today - last).days >= cfg.neglect_days:
                add(f"subject:{s.id}:{last}", "Subject may need attention",
                    "No study time was recorded for this subject within the configured window.",
                    {"subject": s.name, "last_recorded_or_created": str(last), "days": (today-last).days},
                    "Check for unlogged study or consider a short revision session.", "Review subject: " + (s.name or str(s.id)))
    if "workouts" in checks:
        from app.analytics_metrics import planning_events
        for e in planning_events(db, user, "fitness"):
            if not e["attended"] and e["day"] <= str(today):
                add("missed-workout:" + e["day"], "Workout marked missed",
                    "A training session was explicitly marked absent.", {"day": e["day"]},
                    "Check recovery and whether the next session still fits.", "Review training routine")
        for b in scheduled_days(db, user, today-timedelta(days=cfg.neglect_days), today+timedelta(days=1), zone, local):
            if b["area"] == "fitness" and b["state"] == "missed":
                add("missed-block:" + b["id"] + ":" + b["start"], "Training block unlogged",
                    "A planned fitness block ended without a completion record.",
                    {"title": b["title"], "start": b["start"]},
                    "Check whether the session happened before rescheduling.", "Review missed training block")
    if "goals" in checks:
        observations = dict(state.get("goals", {}))
        active = {}
        for g in db.scalars(select(PersonalGoal).where(PersonalGoal.user_id == user, PersonalGoal.status == "active")):
            percent = goal_view(db, g)["progress"]["percent"]
            old = observations.get(str(g.id))
            since = old["since"] if old and old["percent"] == percent else str(today)
            active[str(g.id)] = {"percent": percent, "since": since}
            if (today-date.fromisoformat(since)).days >= cfg.stall_days:
                add(f"stall:{g.id}:{since}", "Goal progress has stalled",
                    "Observed goal progress has not changed during the configured window.",
                    {"goal": g.objective, "percent": percent, "unchanged_since": since},
                    "Review blockers or update missing progress.", "Review goal: " + g.objective)
        state["goals"] = active
    if "workload" in checks:
        availability = rows(db, "availability", user)
        for offset in range(cfg.deadline_days + 1):
            day = today + timedelta(days=offset)
            windows = sorted((a.start_minute, a.end_minute) for a in availability
                             if a.weekday == day.weekday() and a.start_minute is not None and a.end_minute is not None)
            merged = []
            for a, b in windows:
                if merged and a <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
                else:
                    merged.append((a, b))
            available = sum(b-a for a,b in merged)
            scheduled = sum(max(0, int((datetime.fromisoformat(b["end"])-datetime.fromisoformat(b["start"])).total_seconds()/60))
                for b in blocks if b["start"][:10] == str(day) and b["area"] != "rest")
            cap = min(cfg.workload_minutes, available) if availability else cfg.workload_minutes
            if scheduled > cap:
                add(f"load:{day}:{scheduled}:{cap}", "Workload exceeds capacity",
                    "Approved scheduled minutes exceed the configured or available daily capacity.",
                    {"day": str(day), "scheduled_minutes": scheduled, "capacity_minutes": cap},
                    "Consider moving flexible work or reducing its scope.", "Review workload for " + str(day))
        unscheduled = sum(max(0, t.duration_minutes or 0) for t in tasks if not ended(t.status))
        if unscheduled > cfg.workload_minutes:
            add("backlog:" + str(unscheduled), "Large open task backlog",
                "Open task estimates exceed one configured day of work. These tasks may span multiple days.",
                {"open_task_minutes": unscheduled, "daily_budget": cfg.workload_minutes},
                "Prioritize the backlog across several days.", "Prioritize open tasks")
    return output, state
