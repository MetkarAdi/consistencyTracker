"""Evidence-backed weekly report findings. AI can rank facts, never invent metrics."""
from datetime import timedelta
from app.analytics_detail import detail, totals

def report_data(db, user, start, zone, now):
    elapsed = min(7, (now.date()-start).days + 1)
    end = start + timedelta(days=elapsed)
    previous_start = start - timedelta(days=7)
    current = totals(detail(db, user, start, end, zone, now)["days"], now.date())
    previous = totals(detail(db, user, previous_start, previous_start+timedelta(days=elapsed), zone, now)["days"], now.date())
    findings, suggestions = [], []
    def fact(id, kind, text):
        findings.append({"id": id, "kind": kind, "text": text})
    def advice(id, title, evidence, action):
        suggestions.append({"id": id, "title": title, "evidence": evidence, "action": action})
    for key, label, unit in (("study_minutes", "Study time", "minutes"), ("office_minutes", "Office activity", "minutes"),
                             ("workouts", "Training days", "days"), ("active_days", "Active days", "days")):
        a, b = current[key], previous[key]
        if not a and not b:
            continue
        delta = a-b
        kind = "improvement" if delta > 0 else "setback" if delta < 0 else "steady"
        change = f", {abs(delta)} {'more' if delta > 0 else 'fewer'}" if delta else ", unchanged"
        fact(key, kind, f"{label}: {a} {unit} recorded versus {b} in the comparable prior period{change}.")
    if current["unlogged"]:
        fact("unlogged", "setback", f"{current['unlogged']} ended schedule blocks have no completion record.")
        advice("review_blocks", "Review ended blocks", f"{current['unlogged']} blocks lack completion records.",
               "Check whether they happened before moving unfinished work.")
    if current["postponed"]:
        fact("postponed", "pattern", f"{current['postponed']} postponements were recorded through schedule revisions or task status changes.")
        advice("review_postponed", "Review postponed work", f"{current['postponed']} postponements were recorded.",
               "Check capacity and split or reprioritize the affected work.")
    if current["deadline_misses"]:
        fact("deadlines", "setback", f"{current['deadline_misses']} ended blocks passed their deadline without completion.")
        advice("review_deadlines", "Review deadlines", "Some deadline-bound blocks lack completion.",
               "Check remaining work and available time before revising the plan.")
    if current["milestone_completions"] or current["goal_completions"]:
        fact("goals", "pattern", f"{current['goal_completions']} goals and {current['milestone_completions']} milestones were completed.")
    if current["study_minutes"] < previous["study_minutes"]:
        advice("study", "Review study capacity", "Recorded study time is lower than in the comparable period.",
               "Check for missing logs or adjust study blocks to fit available time.")
    if current["workouts"] < previous["workouts"]:
        advice("training", "Check training rhythm", "Fewer training days were recorded.",
               "Consider recovery needs and check whether sessions were logged.")
    if not current["active_days"]:
        fact("no_logs", "unknown", "No activity was recorded in this period. Missing logs do not establish inactivity.")
    if not findings:
        fact("steady", "steady", "There are no comparable recorded changes for this period.")
    if not suggestions:
        advice("review", "Review next week", "No specific adjustment is supported by the recorded comparisons.",
               "Review upcoming commitments and choose priorities for the next week.")
    return {"start": str(start), "end_exclusive": str(end), "previous_start": str(previous_start),
            "previous_end_exclusive": str(previous_start+timedelta(days=elapsed)), "current": current,
            "previous": previous, "findings": findings, "suggestions": suggestions}

def selected_report(report, finding_ids, suggestion_ids):
    f = {x["id"]: x for x in report["findings"]}
    s = {x["id"]: x for x in report["suggestions"]}
    if not finding_ids or len(set(finding_ids)) != len(finding_ids) or not set(finding_ids) <= f.keys():
        raise ValueError("Invalid finding IDs")
    if not suggestion_ids or len(set(suggestion_ids)) != len(suggestion_ids) or not set(suggestion_ids) <= s.keys():
        raise ValueError("Invalid suggestion IDs")
    # Preserve evidence of both gains and setbacks when they exist.
    for kind in ("improvement", "setback"):
        if any(x["kind"] == kind for x in f.values()) and not any(f[id]["kind"] == kind for id in finding_ids):
            raise ValueError("Report omitted a material trend")
    return {**report, "findings": [f[id] for id in finding_ids], "suggestions": [s[id] for id in suggestion_ids]}
