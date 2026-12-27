"""Deterministic five-minute local-time scheduling with CP-SAT."""
from collections import defaultdict
from datetime import timedelta
from ortools.sat.python import cp_model
from app.schedule_schemas import ScheduleInput, Placement

STEP = timedelta(minutes=5)

def contains(window, start, end):
    return window.start <= start and end <= window.end


def candidates(req, item):
    origin = req.horizon.start
    if item.fixed_start and item.id not in req.movable_fixed_ids:
        if item.deadline and item.fixed_start + timedelta(minutes=item.minutes) > item.deadline:
            return {}
        return {int((item.fixed_start-origin)/STEP): (0, 0)}
    result = {}
    duration = timedelta(minutes=item.minutes)
    reserve = timedelta(minutes=item.minutes + item.recovery_minutes)
    t = origin
    while t + reserve <= req.horizon.end:
        end = t + duration
        # Flexible work stays within one calendar day for workload accounting.
        same_day = t.date() == (end - timedelta(microseconds=1)).date()
        available = any(contains(w, t, end) for w in req.availability)
        permitted = not item.windows or any(contains(w, t, end) for w in item.windows)
        original = item.fixed_start == t
        if (original or (available and permitted and (same_day or item.fixed_start))) and (
            not item.deadline or end <= item.deadline
        ):
            preference = int(bool(item.preferred) and not any(contains(w, t, end) for w in item.preferred))
            shift = abs(int((t-item.fixed_start)/STEP)) if item.fixed_start else 0
            result[int((t-origin)/STEP)] = (preference, shift)
        t += STEP
    return result


def validate_placements(req: ScheduleInput, placements: list[Placement]):
    items = {i.id: i for i in req.items}
    starts = {}
    occupied = []
    daily = defaultdict(int)
    for p in placements:
        if p.id not in items or p.id in starts or p.start.tzinfo:
            raise ValueError("Unknown, repeated or offset placement")
        item = items[p.id]
        delta = (p.start - req.horizon.start) / STEP
        if not delta.is_integer() or int(delta) not in candidates(req, item):
            raise ValueError(f"{p.id} is outside its permitted windows or deadline")
        end = p.start + timedelta(minutes=item.minutes + item.recovery_minutes)
        occupied.append((p.start, end, p.id))
        starts[p.id] = p.start
        if not item.fixed_start:
            daily[p.start.date()] += item.minutes
    missing = [i.id for i in req.items if (i.required or i.fixed_start) and i.id not in starts]
    if missing:
        raise ValueError("Required items missing: " + ", ".join(missing))
    occupied.sort()
    for a, b in zip(occupied, occupied[1:]):
        if a[1] > b[0]:
            raise ValueError(f"Conflict between {a[2]} and {b[2]}")
    if any(n > req.daily_flexible_minutes for n in daily.values()):
        raise ValueError("Daily flexible workload exceeds the limit")
    return starts


def describe(req, placements, advice=None, status="edited"):
    starts = validate_placements(req, placements)
    items = {i.id: i for i in req.items}
    blocks = []
    advice_by_id = {a["id"]: a for a in (advice or {}).get("items", [])}
    for id, start in sorted(starts.items(), key=lambda pair: pair[1]):
        i = items[id]
        preferred = any(contains(w, start, start + timedelta(minutes=i.minutes)) for w in i.preferred)
        reason = "Fixed commitment" if i.fixed_start == start else (
            "Within preferred window" if preferred else "Within available time and deadline")
        blocks.append({"id": id, "title": i.title, "area": i.area, "start": start.isoformat(),
                       "end": (start + timedelta(minutes=i.minutes)).isoformat(),
                       "recovery_minutes": i.recovery_minutes, "explanation": reason,
                       "priority_explanation": advice_by_id.get(id, {}).get("explanation")})
    omitted = [i for i in req.items if i.id not in starts]
    return {"status": status, "blocks": blocks, "unplanned": [i.id for i in omitted],
            "unplanned_reasons": {i.id: ("No permitted window before deadline" if not candidates(req, i)
                else "Deferred to satisfy capacity or higher-priority tasks") for i in omitted},
            "advice": advice, "explanation": "Respects fixed times, availability, deadlines, recovery and daily limits."}


def solve(req: ScheduleInput, advice=None):
    model = cp_model.CpModel()
    intervals, entries, penalties, daily = [], [], [], defaultdict(list)
    horizon = int((req.horizon.end-req.horizon.start)/STEP)
    priorities = {a["id"]: a["priority"] for a in (advice or {}).get("items", [])}
    locked = sorted((i.fixed_start, i.fixed_start + timedelta(minutes=i.minutes + i.recovery_minutes), i.id)
                    for i in req.items if i.fixed_start and i.id not in req.movable_fixed_ids)
    for a, b in zip(locked, locked[1:]):
        if a[1] > b[0]:
            return {"status": "infeasible", "conflicts": [f"Fixed commitments {a[2]} and {b[2]} overlap"]}
    for n, item in enumerate(req.items):
        choices = candidates(req, item)
        if not choices and (item.required or item.fixed_start):
            return {"status": "infeasible", "conflicts": [f"No permitted time for {item.id}"]}
        present = model.new_bool_var(f"present_{n}")
        if item.required or item.fixed_start:
            model.add(present == 1)
        # A sentinel start is used only for absent optional items.
        start = model.new_int_var(0, horizon, f"start_{n}")
        day = model.new_int_var(-1, 15, f"day_{n}")
        cost = model.new_int_var(0, 2 * horizon + 500, f"cost_{n}")
        rows = [(0, -1, 0, 0)]
        for tick, (pref, shift) in choices.items():
            t = req.horizon.start + tick * STEP
            rows.append((tick, (t.date()-req.horizon.start.date()).days, pref * 100 + shift * 2 + tick // 12, 1))
        model.add_allowed_assignments([start, day, cost, present], rows)
        interval = model.new_optional_fixed_size_interval_var(start,
            (item.minutes + item.recovery_minutes)//5, present, f"interval_{n}")
        intervals.append(interval)
        suggested = priorities.get(item.id, item.priority)
        priority = max(item.priority - 1, min(item.priority + 1, suggested))
        penalties.append(cost * priority)
        if not item.required and not item.fixed_start:
            penalties.append((1-present) * (100000 + 10000 * priority))
        if not item.fixed_start:
            for d in range(15):
                flag = model.new_bool_var(f"day_{n}_{d}")
                model.add(day == d).only_enforce_if(flag)
                model.add(day != d).only_enforce_if(flag.Not())
                daily[d].append(flag * item.minutes)
        entries.append((item, start, present))
    model.add_no_overlap(intervals)
    peak = model.new_int_var(0, req.daily_flexible_minutes, "peak")
    for terms in daily.values():
        model.add(sum(terms) <= peak)
    model.minimize(sum(penalties) + peak * 2)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 8
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"status": "infeasible" if status == cp_model.INFEASIBLE else "timeout",
                "conflicts": ["Required commitments cannot be placed together within the supplied constraints."]}
    placements = [Placement(id=i.id, start=req.horizon.start + solver.value(s)*STEP)
                  for i, s, p in entries if solver.value(p)]
    return describe(req, placements, advice, "optimal" if status == cp_model.OPTIMAL else "feasible")
