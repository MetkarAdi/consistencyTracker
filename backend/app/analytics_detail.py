"""Interactive analytics from recorded activities and approved schedule versions."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from app.analytics_metrics import local_dt, scheduled_days
from app.models import MODELS, PlanningEvent, SyncEntity, ScheduleVersion, PersonalGoal, PersonalChange, RecordRevision
from app.personal_context import goal_view
from sqlalchemy import select

def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

def rows(db, table, user):
    m = MODELS[table]
    return list(db.scalars(select(m).where(m.user_id == user, m.archived_at.is_(None))))

def detail(db, user, start, end, zone, now):
    today = now.date()
    def day_of(dt):
        return local_dt(dt, zone).date() if dt else None
    def number(v):
        return max(0, v or 0)
    def included(d):
        return d is not None and start <= d < end and d <= today
    days = {}
    d = start
    while d < end:
        days[d] = {"day": str(d), "planned_minutes": 0, "actual_minutes": 0, "actual_blocks_logged": 0, "blocks": 0,
            "completed": 0, "unlogged": 0, "postponed": 0, "deadline_misses": 0,
            "study_minutes": 0, "office_minutes": 0, "fitness_minutes": 0, "workouts": 0,
            "volume_kg": 0, "sets_with_load": 0, "sets_without_load": 0, "active": False,
            "goal_completions": 0, "milestone_completions": 0}
        d += timedelta(days=1)
    blocks = scheduled_days(db, user, start, end, zone, now)
    for b in blocks:
        if b["area"] == "rest":
            continue
        d = date.fromisoformat(b["start"][:10])
        row = days[d]
        row["blocks"] += 1
        row["planned_minutes"] += int((datetime.fromisoformat(b["end"])-datetime.fromisoformat(b["start"])).total_seconds()/60)
        if d <= today:
            row["actual_minutes"] += number(b["actual_minutes"])
            row["actual_blocks_logged"] += int(bool(b["complete"] or b["actual_minutes"]))
            row["completed"] += int(b["complete"])
            row["unlogged"] += int(b["state"] == "missed")
            row["active"] |= bool(b["complete"] or b["actual_minutes"])

    versions = list(db.scalars(select(ScheduleVersion).where(ScheduleVersion.user_id == user,
        ScheduleVersion.state == "approved").order_by(ScheduleVersion.approved_at, ScheduleVersion.id)))
    by_id = {v.id: v for v in versions}
    postponements = []
    for v in versions:
        approved = utc(v.approved_at).astimezone(zone).date() if v.approved_at else None
        parent = by_id.get(v.parent_id)
        if not included(approved) or not parent:
            continue
        old = {b["id"]: b for b in parent.result.get("blocks", [])}
        for b in v.result.get("blocks", []):
            previous = old.get(b["id"])
            if previous and b["start"] > previous["start"] and b.get("area") != "rest":
                days[approved]["postponed"] += 1
                postponements.append({"title": b["title"], "from": previous["start"], "to": b["start"], "kind": "rescheduled",
                                      "day": str(approved)})
    statuses = {}
    for revision in db.scalars(select(RecordRevision).where(RecordRevision.user_id == user,
        RecordRevision.resource == "planning_tasks", RecordRevision.action.in_(("create", "update")))
        .order_by(RecordRevision.id)):
        status = str(revision.snapshot.get("status") or "").lower()
        previous = statuses.get(revision.record_id)
        statuses[revision.record_id] = status
        d = utc(revision.created_at).astimezone(zone).date()
        if status not in ("postponed", "deferred") or status == previous or not included(d):
            continue
        days[d]["postponed"] += 1
        postponements.append({"title": revision.snapshot.get("title") or f"Task #{revision.record_id}",
                              "kind": "status", "day": str(d)})
    for b in blocks:
        if b["state"] != "missed" or b["area"] == "rest":
            continue
        v = by_id.get(b["version_id"])
        item = next((i for i in v.request.get("items", []) if i["id"] == b["id"]), None) if v else None
        if item and item.get("deadline") and item["deadline"] <= now.isoformat():
            days[date.fromisoformat(b["start"][:10])]["deadline_misses"] += 1

    subjects = {s.id: {"id": s.id, "name": s.name, "minutes": 0, "topics": []} for s in rows(db, "subjects", user)}
    topics = {t.id: {"id": t.id, "name": t.name, "subject_id": t.subject_id, "minutes": 0,
                     "status": "unknown"} for t in rows(db, "topics", user)}
    latest = {}
    study = {}
    events = list(db.scalars(select(PlanningEvent).where(PlanningEvent.user_id == user).order_by(PlanningEvent.id)))
    for event in events:
        p = event.payload
        d = date.fromisoformat(p["day"])
        if event.kind != "academic" or d > min(today, end-timedelta(days=1)):
            continue
        key = p["topic_id"]
        if key not in latest or (d, event.id) > latest[key][:2]:
            latest[key] = (d, event.id, p.get("status", "unknown"))
        if included(d):
            study[(d, key)] = study.get((d, key), 0) + number(p.get("minutes"))
    # Detailed academic records take precedence for the same topic and day.
    legacy = defaultdict(int)
    for r in rows(db, "study_sessions", user):
        d = day_of(r.started_at)
        if included(d):
            legacy[(d, r.topic_id)] += number(r.minutes)
    for key, value in legacy.items():
        study.setdefault(key, value)
    synced = [r.payload for r in db.scalars(select(SyncEntity).where(SyncEntity.user_id == user, SyncEntity.kind == "activity"))]
    sync_study = defaultdict(int)
    for p in synced:
        d = date.fromisoformat(p["day"])
        if included(d) and p.get("area") == "university":
            sync_study[(d, p.get("topic_id"))] += number(p.get("minutes"))
    for key, value in sync_study.items():
        study.setdefault(key, value)
    for (d, tid), minutes in study.items():
        days[d]["study_minutes"] += minutes
        if tid in topics:
            topics[tid]["minutes"] += minutes
    for id, t in topics.items():
        if id in latest:
            t["status"] = latest[id][2]
        if t["subject_id"] in subjects:
            s = subjects[t["subject_id"]]
            s["topics"].append(t)
            s["minutes"] += t["minutes"]

    office = defaultdict(int)
    for r in rows(db, "office_activity_logs", user):
        d = day_of(r.occurred_at)
        if included(d):
            office[(d, "logs")] += number(r.minutes)
    logs = {r.id: r.log_date for r in rows(db, "daily_logs", user)}
    for r in rows(db, "activity_events", user):
        d = logs.get(r.daily_log_id)
        if included(d) and (r.kind or "").startswith("office"):
            office[(d, "events")] += number(r.minutes)
    for p in synced:
        d = date.fromisoformat(p["day"])
        if included(d) and p.get("area") == "office":
            office[(d, "sync")] += number(p.get("minutes"))
    for d in days:
        days[d]["office_minutes"] = max((office[(d, source)] for source in ("logs", "events", "sync")), default=0)

    training = {}
    strength = defaultdict(dict)
    def lift(d, exercise, reps, load):
        if included(d) and number(reps):
            key = "sets_with_load" if load is not None and load >= 0 else "sets_without_load"
            days[d][key] += 1
        if included(d) and number(reps) and load is not None and load >= 0:
            value = number(reps) * number(load)
            training[d]["volume"] += value
            if exercise and load > 0:
                strength[exercise][d] = max(strength[exercise].get(d, 0), load)
    for e in events:
        p = e.payload
        d = date.fromisoformat(p["day"])
        if e.kind == "fitness" and included(d) and p.get("attended"):
            entry = training.setdefault(d, {"source": "planning", "minutes": 0, "volume": 0})
            for s in p.get("sets", []):
                lift(d, s.get("exercise_id"), s.get("reps"), s.get("load_kg"))
    recorded_training_days = {date.fromisoformat(e.payload["day"]) for e in events if e.kind == "fitness"}
    workouts = {w.id: day_of(w.started_at) for w in rows(db, "workouts", user)
                if included(day_of(w.started_at)) and day_of(w.started_at) not in recorded_training_days}
    legacy_days = set()
    for d in workouts.values():
        if d not in training:
            legacy_days.add(d)
    for d in legacy_days:
        training[d] = {"source": "legacy", "minutes": 0, "volume": 0}
    for s in rows(db, "workout_sets", user):
        d = workouts.get(s.workout_id)
        if d in legacy_days:
            lift(d, s.exercise_id, s.reps, s.load_kg)
    fitness_minutes = defaultdict(int)
    for p in synced:
        d = date.fromisoformat(p["day"])
        if included(d) and p.get("area") == "fitness":
            fitness_minutes[d] += number(p.get("minutes"))
        if included(d) and p.get("area") == "fitness" and d not in training:
            training[d] = {"source": "sync", "minutes": 0, "volume": 0}
        if included(d) and p.get("area") == "fitness" and training[d]["source"] == "sync":
            training[d]["minutes"] += number(p.get("minutes"))
    for d, t in training.items():
        days[d]["workouts"] = 1
        days[d]["fitness_minutes"] = max(t["minutes"], fitness_minutes[d])
        days[d]["volume_kg"] = round(t["volume"], 2)
    for row in days.values():
        row["active"] |= bool(row["study_minutes"] or row["office_minutes"] or row["workouts"])

    goals = []
    for g in db.scalars(select(PersonalGoal).where(PersonalGoal.user_id == user)):
        if g.status == "archived":
            continue
        view = goal_view(db, g)
        goals.append({"id": g.id, "objective": g.objective, "status": g.status, "percent": view["progress"]["percent"],
                      "milestones": len(g.milestones), "completed_milestones": sum(bool(m.get("complete")) for m in g.milestones)})
    seen_goals, seen_milestones = set(), set()
    for c in db.scalars(select(PersonalChange).where(PersonalChange.user_id == user,
        PersonalChange.kind == "goal", PersonalChange.state == "approved").order_by(PersonalChange.id)):
        d = utc(c.decided_at).astimezone(zone).date() if c.decided_at else None
        if not included(d):
            continue
        old = {m["id"] for m in (c.previous or {}).get("milestones", []) if m.get("complete")}
        for m in c.values.get("milestones", []):
            key = (c.record_id, m["id"])
            if m.get("complete") and m["id"] not in old and key not in seen_milestones:
                days[d]["milestone_completions"] += 1
                seen_milestones.add(key)
        if c.values.get("status") == "completed" and (c.previous or {}).get("status") != "completed" and c.record_id not in seen_goals:
            days[d]["goal_completions"] += 1
            seen_goals.add(c.record_id)
    names = {e.id: e.name for e in rows(db, "exercises", user)}
    strength_data = [{"exercise_id": id, "name": names.get(id) or f"Exercise #{id}", "day": str(d), "kg": kg}
                     for id, values in strength.items() for d, kg in sorted(values.items())]
    return {"days": list(days.values()), "subjects": list(subjects.values()), "goals": goals,
            "strength": sorted(strength_data, key=lambda x: x["day"]), "postponements": postponements}

def totals(days, today):
    keys = ("planned_minutes", "actual_minutes", "actual_blocks_logged", "blocks", "completed", "unlogged", "postponed", "deadline_misses",
            "study_minutes", "office_minutes", "fitness_minutes", "workouts", "volume_kg",
            "goal_completions", "milestone_completions", "sets_with_load", "sets_without_load")
    result = {key: sum(d[key] for d in days) for key in keys}
    elapsed = [d for d in days if d["day"] <= str(today)]
    result["active_days"] = sum(d["active"] for d in elapsed)
    result["elapsed_days"] = len(elapsed)
    result["consistency"] = round(result["active_days"] / len(elapsed), 3) if elapsed else None
    return result

def buckets(days, grouping, today):
    grouped = {}
    for row in days:
        d = date.fromisoformat(row["day"])
        key = d if grouping == "day" else d-timedelta(days=d.weekday()) if grouping == "week" else d.replace(day=1)
        grouped.setdefault(str(key), []).append(row)
    return [{"day": key, **totals(values, today)} for key, values in grouped.items()]
