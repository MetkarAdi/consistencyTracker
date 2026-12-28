"""Rebuild auditable progression from recorded work. XP is never awarded for visits."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from sqlalchemy import select
from app.models import (MODELS, PlanningEvent, SyncEntity, RecordRevision, PersonalChange,
    PersonalGoal, ProgressCredit, WeeklyChallengeSet)
from app.analytics_metrics import local_dt
from app.automation import utc

AREAS = ("academic", "fitness", "office")

def monday(day):
    return day - timedelta(days=day.weekday())

def eligible(profile, day):
    return any(date.fromisoformat(p["start"]) <= day and
               (not p.get("end") or day <= date.fromisoformat(p["end"])) for p in profile.periods)

def collect(db, user, zone, today, profile):
    """Use the largest daily total across overlapping recording systems."""
    daily = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    best_load = {}
    def day_of(dt):
        return local_dt(dt, zone).date() if dt else None
    def add(area, day, source, amount):
        if day and day <= today and amount and amount > 0:
            daily[area][day][source] += amount
    def records(table):
        m = MODELS[table]
        return list(db.scalars(select(m).where(m.user_id == user, m.archived_at.is_(None))))
    for e in db.scalars(select(PlanningEvent).where(PlanningEvent.user_id == user)):
        p = e.payload
        d = date.fromisoformat(p["day"])
        if e.kind == "academic":
            add("academic", d, "planning", p.get("minutes", 0))
        elif e.kind == "fitness" and p.get("attended"):
            add("fitness", d, "planning", 1)
            for s in p.get("sets", []) if d <= today and eligible(profile, d) else []:
                key = s.get("exercise_id")
                load = s.get("load_kg")
                if key and load is not None and s.get("reps", 0) > 0 and load > 0:
                    best_load[key] = max(best_load.get(key, (0, d)), (load, d))
    for r in records("study_sessions"):
        add("academic", day_of(r.started_at), "sessions", r.minutes)
    workouts = records("workouts")
    workout_days = {w.id: day_of(w.started_at) for w in workouts}
    for d in set(workout_days.values()):
        add("fitness", d, "workouts", 1)
    for s in records("workout_sets"):
        d = workout_days.get(s.workout_id)
        if d and d <= today and eligible(profile, d) and s.exercise_id and s.load_kg and s.load_kg > 0 and s.reps and s.reps > 0:
            best_load[s.exercise_id] = max(best_load.get(s.exercise_id, (0, d)), (s.load_kg, d))
    logs = {r.id: r.log_date for r in records("daily_logs")}
    for e in records("activity_events"):
        if e.kind == "office_learning":
            add("office", logs.get(e.daily_log_id), "events", e.minutes)
    for r in db.scalars(select(SyncEntity).where(SyncEntity.user_id == user, SyncEntity.kind == "activity")):
        p = r.payload
        d = date.fromisoformat(p["day"])
        area = {"university": "academic", "fitness": "fitness", "office": "office"}.get(p.get("area"))
        if area == "fitness" and p.get("minutes", 0) >= 20:
            # Multiple logs on the same day count as a single training day.
            if d <= today:
                daily[area][d]["sync"] = 1
        elif area == "academic" or (area == "office" and p.get("mode") in ("learning", "practice", "revision")):
            add(area, d, "sync", p.get("minutes", 0))
    return {a: {d: min(1, max(s.values())) if a == "fitness" else max(s.values())
                for d, s in daily[a].items()} for a in AREAS}, best_load

def credits(db, user, profile, daily, today, zone):
    result = {}
    def add(key, area, day, xp, why):
        if day and day <= today and eligible(profile, day):
            result[key] = {"area": area, "day": day, "xp": xp, "explanation": why[:255]}
    for area, values in daily.items():
        for day, amount in values.items():
            if area == "fitness":
                add(f"daily:{area}:{day}", area, day, 30, "Recorded training day")
            elif amount >= 20:
                add(f"daily:{area}:{day}", area, day, 30 if amount >= 45 else 20,
                    f"{amount} minutes of recorded {'study' if area == 'academic' else 'professional learning'}")
    # A completed office task earns credit once, using its first recorded completion.
    tasks = {r.id: r for r in db.scalars(select(MODELS["office_tasks"]).where(
        MODELS["office_tasks"].user_id == user, MODELS["office_tasks"].archived_at.is_(None)))}
    seen = set()
    per_day = defaultdict(int)
    for r in db.scalars(select(RecordRevision).where(RecordRevision.user_id == user,
        RecordRevision.resource == "office_tasks", RecordRevision.action.in_(("create", "update"))).order_by(RecordRevision.id)):
        if r.record_id in seen or str(r.snapshot.get("status", "")).lower() not in ("done", "complete", "completed"):
            continue
        seen.add(r.record_id)
        task = tasks.get(r.record_id)
        d = utc(r.created_at).astimezone(zone).date()
        if task and str(task.status).lower() in ("done", "complete", "completed") and eligible(profile, d) and per_day[d] < 2:
            add(f"office-task:{r.record_id}", "office", d, 20, "Completed office task: " + (task.title or "Task"))
            per_day[d] += 1
    goals = {g.id: g for g in db.scalars(select(PersonalGoal).where(PersonalGoal.user_id == user,
        PersonalGoal.status != "archived"))}
    awarded = set()
    for c in db.scalars(select(PersonalChange).where(PersonalChange.user_id == user, PersonalChange.kind == "goal",
        PersonalChange.state == "approved").order_by(PersonalChange.id)):
        g = goals.get(c.record_id)
        if not g or not c.decided_at:
            continue
        d = utc(c.decided_at).astimezone(zone).date()
        area = next((a for a in AREAS if a in g.areas), "personal")
        current = {m["id"] for m in g.milestones if m.get("complete")}
        previous = {m["id"] for m in (c.previous or {}).get("milestones", []) if m.get("complete")}
        for m in c.values.get("milestones", []):
            key = f"milestone:{g.id}:{m['id']}"
            if m.get("complete") and m["id"] not in previous and m["id"] in current and key not in awarded and eligible(profile, d):
                add(key, area, d, 15, "Goal milestone: " + m["title"])
                awarded.add(key)
        key = f"goal:{g.id}"
        if c.values.get("status") == "completed" and (c.previous or {}).get("status") != "completed" and g.status == "completed" and key not in awarded:
            add(key, area, d, 40, "Completed goal: " + g.objective)
            awarded.add(key)
    return result

def streak(days, today):
    """One missed day may be recovered per rolling seven days."""
    ordered = sorted(set(days))
    count = longest = 0
    last = grace = None
    for d in ordered:
        gap = (d-last).days if last else 0
        if gap == 1 or (gap == 2 and (not grace or (d-grace).days >= 7)):
            count += 1
            if gap == 2:
                grace = d - timedelta(days=1)
        else:
            count, grace = 1, None
        longest = max(longest, count)
        last = d
    gap = (today-last).days if last else None
    grace_available = bool(last and (not grace or (today-grace).days >= 7))
    current = count if gap is not None and (gap <= 1 or (gap == 2 and grace_available)) else 0
    return {"current": current, "best": longest, "recovery_available": grace_available,
            "recovering": bool(current and gap == 2)}

def level(xp):
    # Level 1 starts at zero, each successive level requires 100 additional XP.
    n, floor = 1, 0
    while xp >= floor + 100 * n:
        floor += 100 * n
        n += 1
    return {"level": n, "xp": xp, "level_xp": xp-floor, "level_target": 100*n}

def refresh(db, user, profile, now):
    zone = ZoneInfo(profile.timezone)
    today = now.astimezone(zone).date()
    daily, loads = collect(db, user, zone, today, profile)
    desired = credits(db, user, profile, daily, today, zone)
    # Challenges credit once, only when accepted and the recorded target is met.
    for batch in db.scalars(select(WeeklyChallengeSet).where(WeeklyChallengeSet.user_id == user)):
        for ch in batch.challenges:
            if ch["area"] not in batch.accepted:
                continue
            start = max(batch.week, date.fromisoformat(batch.accepted[ch["area"]]))
            end = min(batch.week + timedelta(days=7), today + timedelta(days=1))
            amount = sum(v for d,v in daily[ch["area"]].items() if start <= d < end and eligible(profile, d))
            if amount >= ch["target"]:
                day = next((d for d in sorted(daily[ch["area"]]) if start <= d < end and eligible(profile, d)
                    and sum(v for k,v in daily[ch["area"]].items() if start <= k <= d and eligible(profile, k)) >= ch["target"]), None)
                if day:
                    desired[f"challenge:{batch.id}:{ch['area']}"] = {"area": ch["area"], "day": day, "xp": 20,
                        "explanation": "Completed weekly challenge: " + ch["title"][:180]}
    old = {c.source_key: c for c in db.scalars(select(ProgressCredit).where(ProgressCredit.user_id == user))}
    for key, row in old.items():
        if key not in desired:
            row.active = False
    for key, values in desired.items():
        row = old.get(key)
        if row:
            for k,v in values.items():
                setattr(row, k, v)
            row.active = True
        else:
            db.add(ProgressCredit(user_id=user, source_key=key, active=True, **values))
    db.flush()
    return daily, loads, desired, today

def summarize(profile, daily, loads, desired, today):
    def view(area=None):
        entries = [v for v in desired.values() if area is None or v["area"] == area]
        return {**level(sum(v["xp"] for v in entries)), "streak": streak([v["day"] for v in entries], today)}
    overall = view()
    achievements = []
    for label, threshold in [("First steps", 1), ("Foundation", 100), ("Momentum", 500), ("Sustained practice", 1000)]:
        achievements.append({"name": label, "unlocked": overall["xp"] >= threshold, "threshold": threshold})
    for label, threshold in [("Three active days", 3), ("Seven active days", 7)]:
        achievements.append({"name": label, "unlocked": overall["streak"]["best"] >= threshold, "threshold": None})
    bests = []
    for area in AREAS:
        values = [(v,d) for d,v in daily[area].items() if eligible(profile, d)]
        if area == "fitness" and values:
            weeks = defaultdict(list)
            for _, d in values:
                weeks[d - timedelta(days=d.weekday())].append(d)
            week, days = max(weeks.items(), key=lambda x: (len(x[1]), x[0]))
            bests.append({"area": area, "label": "Most training days in a week", "value": len(days), "day": str(week)})
        elif values:
            value, day = max(values)
            bests.append({"area": area, "label": "Most minutes in a day",
                          "value": value, "unit": "min", "day": str(day)})
    for id, (load, day) in sorted(loads.items()):
        if eligible(profile, day):
            bests.append({"area": "fitness", "label": f"Exercise #{id} maximum load", "value": load,
                          "unit": "kg", "day": str(day)})
    milestones = [{"xp": n, "reached": overall["xp"] >= n} for n in (100, 500, 1000, 2500, 5000)]
    return {"overall": overall, "areas": {a: view(a) for a in AREAS}, "achievements": achievements,
            "milestones": milestones, "bests": bests,
            "recent": [{"area": v["area"], "day": str(v["day"]), "xp": v["xp"], "explanation": v["explanation"]}
                       for v in sorted(desired.values(), key=lambda v: v["day"], reverse=True)[:20]]}
