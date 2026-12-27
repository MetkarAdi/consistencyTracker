"""Database-derived metrics. All ranges use local dates and an exclusive end."""
from collections import defaultdict
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException
from sqlalchemy import select

from app.models import MODELS, PlanningEvent, ScheduleVersion, ScheduleActual, SyncEntity
from app.planning_routes import owned_rows


def zone_for(name):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise HTTPException(422, "Unknown time zone") from exc


def local_dt(value, zone):
    return value.astimezone(zone).replace(tzinfo=None) if value.tzinfo else value


def bounds(anchor, period):
    if period == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=7)
    start = anchor.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1)
    return start, end


def planning_events(db, user, kind):
    return [r.payload for r in db.scalars(select(PlanningEvent).where(
        PlanningEvent.user_id == user, PlanningEvent.kind == kind).order_by(PlanningEvent.id))]


def schedule_rows(db, user):
    return list(db.scalars(select(ScheduleVersion).where(ScheduleVersion.user_id == user,
        ScheduleVersion.state == "approved").order_by(ScheduleVersion.approved_at.desc(), ScheduleVersion.id.desc())))


def scheduled_days(db, user, start, end, zone, now):
    versions = schedule_rows(db, user)
    by_id = {v.id: v for v in versions}
    actuals = {}
    for a in db.scalars(select(ScheduleActual).where(ScheduleActual.user_id == user).order_by(ScheduleActual.id)):
        actuals[(a.version_id, a.item_id)] = a
    entries = []
    day = start
    while day < end:
        left, right = datetime.combine(day, time.min), datetime.combine(day + timedelta(days=1), time.min)
        chosen = None
        for v in versions:
            z = zone_for(v.request["timezone"])
            h = v.request["horizon"]
            a = local_dt(datetime.fromisoformat(h["start"]).replace(tzinfo=z), zone)
            b = local_dt(datetime.fromisoformat(h["end"]).replace(tzinfo=z), zone)
            if a < right and b > left:
                chosen = v
                break
        if chosen:
            lineage, current = [], chosen
            while current and current.id not in lineage:
                lineage.append(current.id)
                current = by_id.get(current.parent_id)
            blocks = list(chosen.result["blocks"])
            included = {b["id"] for b in blocks}
            # Completed tasks removed by replanning still count in their original slots.
            for vid in lineage[1:]:
                for b in by_id[vid].result["blocks"]:
                    a = actuals.get((vid, b["id"]))
                    if b["id"] not in included and a and a.complete:
                        blocks.append(b)
                        included.add(b["id"])
            z = zone_for(chosen.request["timezone"])
            for b in blocks:
                at = local_dt(datetime.fromisoformat(b["start"]).replace(tzinfo=z), zone)
                if not left <= at < right:
                    continue
                actual = next((actuals[(vid, b["id"])] for vid in lineage if (vid, b["id"]) in actuals), None)
                finish = local_dt(datetime.fromisoformat(b["end"]).replace(tzinfo=z), zone)
                complete = bool(actual and actual.complete)
                entries.append({**b, "start": at.isoformat(), "end": finish.isoformat(),
                    "version_id": chosen.id, "complete": complete, "actual_minutes": actual.actual_minutes if actual else 0,
                    "state": "completed" if complete else "missed" if finish < now else "pending"})
        day += timedelta(days=1)
    return sorted(entries, key=lambda x: x["start"])


def calculate(db, user, start, end, zone, now):
    def in_range(d):
        return d is not None and start <= d < end and d <= now.date()
    def dt_day(d):
        return local_dt(d, zone).date() if d else None
    def num(v):
        return max(0, v or 0)
    def day_key(s):
        return date.fromisoformat(s[:10])
    synced = [r.payload for r in db.scalars(select(SyncEntity).where(
        SyncEntity.user_id == user, SyncEntity.kind == "activity"))
        if in_range(day_key(r.payload["day"]))]
    office_logs = [r for r in owned_rows(db, "office_activity_logs", user) if in_range(dt_day(r.occurred_at))]
    daily_logs = [r for r in owned_rows(db, "daily_logs", user) if in_range(r.log_date)]
    log_ids = {r.id for r in daily_logs}
    learning = [r for r in owned_rows(db, "activity_events", user)
                if r.daily_log_id in log_ids and r.kind == "office_learning"]
    academic = [e for e in planning_events(db, user, "academic") if in_range(day_key(e["day"]))]
    # Prefer detailed planning events over legacy sessions for the same topic and day.
    detailed = {(e["topic_id"], day_key(e["day"])) for e in academic}
    legacy = [r for r in owned_rows(db, "study_sessions", user)
              if in_range(dt_day(r.started_at)) and (r.topic_id, dt_day(r.started_at)) not in detailed]
    practice = [r for r in owned_rows(db, "practice_records", user) if in_range(dt_day(r.recorded_at))]
    touched = {e["topic_id"] for e in academic if e["minutes"] > 0} | {r.topic_id for r in legacy if r.topic_id}
    completed_topics = {e["topic_id"] for e in academic if e["status"] == "complete"}
    fitness = [e for e in planning_events(db, user, "fitness") if in_range(day_key(e["day"]))]
    fitness_days = {day_key(e["day"]) for e in fitness}
    workouts = [r for r in owned_rows(db, "workouts", user)
                if in_range(dt_day(r.started_at)) and dt_day(r.started_at) not in fitness_days]
    workout_days = {r.id: dt_day(r.started_at) for r in workouts}
    old_sets = [r for r in owned_rows(db, "workout_sets", user) if r.workout_id in workout_days]
    sets = [(day_key(e["day"]), s["exercise_id"], s["reps"], s["load_kg"])
            for e in fitness if e["attended"] for s in e["sets"]]
    sets += [(workout_days[r.workout_id], r.exercise_id, r.reps, r.load_kg) for r in old_sets]
    loads = defaultdict(lambda: defaultdict(float))
    for d, exercise, reps, load in sets:
        if exercise and load is not None and reps:
            loads[exercise][d] = max(loads[exercise][d], load)
    progression = []
    for exercise, days in sorted(loads.items()):
        if len(days) >= 2:
            first, last = min(days), max(days)
            progression.append({"exercise_id": exercise, "first_day": str(first), "last_day": str(last),
                "first_max_kg": days[first], "last_max_kg": days[last],
                "change_kg": round(days[last] - days[first], 2)})
    schedule = [b for b in scheduled_days(db, user, start, end, zone, now) if b["area"] != "rest"]
    past = [b for b in schedule if b["state"] in ("completed", "missed")]
    completed = sum(b["complete"] for b in schedule)
    missed = sum(b["state"] == "missed" for b in schedule)
    topic_ids = {r.id for r in owned_rows(db, "topics", user)}
    touched |= {e["topic_id"] for e in synced if e["area"] == "university" and e.get("topic_id") in topic_ids}
    total_topics = len(topic_ids)
    active_log_ids = {e.daily_log_id for e in owned_rows(db, "activity_events", user) if num(e.minutes) > 0}
    activity_days = {r.log_date for r in daily_logs if r.id in active_log_ids}
    days_active = ({day_key(e["day"]) for e in synced} | activity_days | {dt_day(r.occurred_at) for r in office_logs} |
        {day_key(e["day"]) for e in academic if e["minutes"] > 0} |
        {dt_day(r.started_at) for r in legacy} |
        {day_key(e["day"]) for e in fitness if e["attended"]} |
        set(workout_days.values()) | {day_key(b["start"]) for b in schedule if b["complete"]})
    days_active = {str(d) for d in days_active if d and start <= d < end and d <= now.date()}
    elapsed_days = max(0, (min(end, now.date() + timedelta(days=1)) - start).days)
    return {"start": str(start), "end_exclusive": str(end),
        "office": {"activity_minutes": sum(num(r.minutes) for r in office_logs) + sum(e["minutes"] for e in synced if e["area"] == "office"),
                   "activity_logs": len(office_logs) + sum(e["area"] == "office" for e in synced),
                   "learning_minutes": sum(num(r.minutes) for r in learning) + sum(e["minutes"] for e in synced if e["area"] == "office" and e.get("mode") == "learning")},
        "study": {"minutes": sum(e["minutes"] for e in academic) + sum(num(r.minutes) for r in legacy) + sum(e["minutes"] for e in synced if e["area"] == "university"),
                  "topics_touched": len(touched), "topics_completed": len(completed_topics),
                  "total_topics": total_topics, "practice_sessions": sum(e["mode"] == "practice" for e in academic) + sum(e["area"] == "university" and e.get("mode") == "practice" for e in synced),
                  "practice_records": len(practice), "revision_minutes": sum(e["minutes"] for e in academic if e["mode"] == "revision") + sum(e["minutes"] for e in synced if e["area"] == "university" and e.get("mode") == "revision")},
        "fitness": {"attended_sessions": sum(e["attended"] for e in fitness),
                    "recorded_workouts": len(workouts), "logged_fitness_activities": sum(e["area"] == "fitness" for e in synced), "missed_sessions": sum(not e["attended"] for e in fitness),
                    "sets": len(sets), "reps": sum(num(r) for _, _, r, _ in sets),
                    "volume_kg": round(sum(num(r)*num(w) for _, _, r, w in sets if w is not None), 2),
                    "sets_without_load": sum(w is None for _, _, _, w in sets), "progression": progression},
        "schedule": {"planned": len(schedule), "completed": completed, "missed": missed,
                     "pending": len(schedule)-completed-missed, "actual_minutes": sum(b["actual_minutes"] for b in schedule),
                     "completion_rate": round(completed / len(past), 3) if past else None},
        "consistency": {"active_days": len(days_active), "elapsed_days": elapsed_days,
                        "rate": round(len(days_active)/elapsed_days, 3) if elapsed_days else None}}
