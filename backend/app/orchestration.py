"""Read-only specialist coordination. Domain writes remain in the approval workflow."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, func

from app.ai import generate
from app.models import PlanningEvent, PlanningVersion, ScheduleVersion, ScheduleActual, SyncEntity, MODELS
from app.planning_schemas import StudyLimits, FitnessLimits, StudyDraft, FitnessDraft
from app.schedule_schemas import ScheduleInput
from app.personal_context import personal_context, FactInput, GoalInput

REFERENCE_RESOURCES = {"subjects", "topics", "equipment", "exercises", "office_projects", "skills",
                       "office_activity_logs", "daily_logs", "activity_events"}

@dataclass(frozen=True)
class AgentSpec:
    responsibility: str
    tools: tuple[str, ...]
    tables: tuple[str, ...]
    kinds: frozenset[str]
    records: frozenset[str]


AGENTS = {
    "academic": AgentSpec("Syllabus, exams, revision and study progress",
        ("academic_records", "academic_history", "approved_plans"),
        ("subjects", "topics", "exams", "materials", "study_sessions", "practice_records"),
        frozenset({"academic", "record"}), frozenset({"subjects", "topics"})),
    "fitness": AgentSpec("Workouts, progression, recovery and consistency",
        ("fitness_records", "fitness_history", "approved_plans"),
        ("fitness_profiles", "equipment", "exercises", "restrictions", "workouts", "workout_sets", "fitness_metrics"),
        frozenset({"fitness", "record"}), frozenset({"equipment", "exercises"})),
    "office": AgentSpec("Professional learning, projects, activities and skills",
        ("office_records", "activity_history"),
        ("office_projects", "office_tasks", "office_activity_logs", "skills", "daily_logs", "activity_events"),
        frozenset({"task", "record"}), frozenset({"office_projects", "skills", "office_activity_logs", "daily_logs", "activity_events"})),
    "planning": AgentSpec("Priorities, availability, commitments and scheduling",
        ("planning_records", "schedule_history", "activity_history", "specialist_findings"),
        ("availability", "commitments", "planning_tasks", "planning_constraints", "office_tasks", "topics", "exercises"),
        frozenset({"task", "schedule", "fact", "goal"}), frozenset()),
}

SUPERVISOR_PERMISSIONS = ("route", "read_specialist_findings", "deduplicate", "select_recommendations")
RECORD_TOOLS = {
    "academic_records": ("subjects", "topics", "exams", "materials", "study_sessions", "practice_records"),
    "fitness_records": ("fitness_profiles", "equipment", "exercises", "restrictions", "workouts", "workout_sets", "fitness_metrics"),
    "office_records": ("office_projects", "office_tasks", "office_activity_logs", "skills", "daily_logs", "activity_events"),
    "planning_records": ("availability", "commitments", "planning_tasks", "planning_constraints", "office_tasks", "topics", "exercises"),
}

def agent_catalog():
    return [{"id": name, "responsibility": spec.responsibility, "tools": list(spec.tools),
             "permissions": ["read_context", "propose"], "action_kinds": sorted(spec.kinds),
             "record_resources": sorted(spec.records)}
            for name, spec in AGENTS.items()] + [
        {"id": "supervisor", "responsibility": "Coordinate specialists and resolve competing proposals",
         "tools": list(SUPERVISOR_PERMISSIONS), "permissions": ["route", "select_recommendations"],
         "action_kinds": []}]


class ContextReader:
    """Bounded, cached read tools. Agents receive values, never a database session."""
    def __init__(self, db, user, zone):
        self.db, self.user, self.zone = db, user, zone
        self.cache = {}

    def records(self, table):
        if table not in {t for spec in AGENTS.values() for t in spec.tables}:
            raise ValueError("Unknown context resource")
        if table not in self.cache:
            model = MODELS[table]
            rows = self.db.scalars(select(model).where(model.user_id == self.user, model.archived_at.is_(None))
                                   .order_by(model.id.desc()).limit(80))
            self.cache[table] = [{c.key: getattr(r, c.key) for c in r.__table__.columns} for r in rows]
        return self.cache[table]

    def history(self, tool):
        key = "history:" + tool
        if key in self.cache:
            return self.cache[key]
        if tool in ("academic_history", "fitness_history"):
            kind = "academic" if tool == "academic_history" else "fitness"
            rows = self.db.scalars(select(PlanningEvent).where(PlanningEvent.user_id == self.user,
                PlanningEvent.kind == kind).order_by(PlanningEvent.id.desc()).limit(30))
            data = [r.payload for r in rows]
        elif tool == "approved_plans":
            rows = self.db.scalars(select(PlanningVersion).where(PlanningVersion.user_id == self.user,
                PlanningVersion.state == "approved").order_by(PlanningVersion.approved_at.desc()).limit(6))
            data = [{"id": r.id, "kind": r.kind, "limits": r.limits, "proposal": r.proposal} for r in rows]
        elif tool == "schedule_history":
            rows = self.db.scalars(select(ScheduleVersion).where(ScheduleVersion.user_id == self.user,
                ScheduleVersion.state == "approved").order_by(ScheduleVersion.approved_at.desc()).limit(3))
            data = [{"id": r.id, "request": r.request, "blocks": r.result["blocks"]} for r in rows]
            actuals = self.db.scalars(select(ScheduleActual).where(ScheduleActual.user_id == self.user)
                .order_by(ScheduleActual.id.desc()).limit(30))
            data = {"versions": data, "actuals": [{"version_id": r.version_id, "item_id": r.item_id,
                "minutes": r.actual_minutes, "complete": r.complete} for r in actuals]}
        elif tool == "activity_history":
            rows = self.db.scalars(select(SyncEntity).where(SyncEntity.user_id == self.user,
                SyncEntity.kind == "activity").order_by(SyncEntity.updated_at.desc()).limit(30))
            data = [r.payload for r in rows]
        else:
            raise ValueError("Unknown read tool")
        self.cache[key] = data
        return data

    def read_tool(self, agent, tool):
        if tool not in AGENTS[agent].tools:
            raise ValueError("Tool is outside this agent's permissions")
        if tool in RECORD_TOOLS:
            return {table: self.records(table) for table in RECORD_TOOLS[tool]}
        if tool == "specialist_findings":
            raise ValueError("Specialist findings are supplied by the supervisor")
        value = self.history(tool)
        if tool == "approved_plans":
            return [p for p in value if p["kind"] == agent]
        return value

    def for_agent(self, agent):
        spec = AGENTS[agent]
        data = {"records": {}, "personal_context": personal_context(self.db, self.user, agent)}
        for tool in spec.tools:
            if tool == "specialist_findings":
                continue
            value = self.read_tool(agent, tool)
            if tool in RECORD_TOOLS:
                data["records"].update(value)
            else:
                data[tool] = value
        # Calculations are derived from records, never supplied by the model.
        if agent == "office":
            logs, tasks = MODELS["office_activity_logs"], MODELS["office_tasks"]
            minutes = self.db.scalar(select(func.sum(logs.minutes)).where(
                logs.user_id == self.user, logs.archived_at.is_(None), logs.minutes > 0))
            open_tasks = self.db.scalar(select(func.count()).select_from(tasks).where(
                tasks.user_id == self.user, tasks.archived_at.is_(None),
                func.lower(func.coalesce(tasks.status, "")).not_in(("done", "complete", "completed", "cancelled"))))
            data["totals"] = {"logged_minutes": minutes or 0, "open_tasks": open_tasks or 0}
        if agent == "academic":
            try:
                zone = ZoneInfo(self.zone)
            except (ZoneInfoNotFoundError, ValueError):
                zone = timezone.utc
            today = datetime.now(zone).date()
            data["upcoming_exams"] = [{"id": r["id"], "days_remaining": (r["exam_date"] - today).days}
                for r in self.records("exams") if r["exam_date"] and r["exam_date"] >= today]
        if agent == "fitness":
            history = self.history("fitness_history")
            data["recent_attendance"] = {"attended": sum(bool(e.get("attended")) for e in history),
                "recorded_sessions": len(history), "window": "latest 30 entries"}
        if agent == "planning":
            minutes = {}
            for r in self.records("availability"):
                if r["weekday"] is not None and r["start_minute"] is not None and r["end_minute"] is not None:
                    minutes[r["weekday"]] = minutes.get(r["weekday"], 0) + max(0, r["end_minute"] - r["start_minute"])
            data["availability_minutes_by_weekday"] = minutes
        return jsonable_encoder(data)


def proposal_key(proposal):
    kind, payload = proposal["kind"], proposal["payload"]
    if kind in ("fact", "goal"):
        if payload.get("record_id"):
            return (kind, payload["record_id"])
        values = payload.get("values", {})
        return (kind, values.get("category"), str(values.get("content", values.get("objective", ""))).strip().casefold())
    if kind == "schedule":
        return ("schedule",)  # One schedule per turn. Alternatives require another review.
    if kind == "task" and payload.get("task_id") is not None:
        return ("task_update", payload.get("resource", "planning_tasks"), payload["task_id"])
    if kind == "record":
        fields = payload.get("fields", {})
        return ("record", payload.get("resource"), str(fields.get("name", "")).strip().casefold(),
                fields.get("subject_id"), fields.get("equipment_id"))
    if kind == "task":
        return ("task", str(payload.get("title", "")).strip().casefold(), payload.get("project_id"))
    if kind in ("academic", "fitness") and payload.get("parent_id") is not None:
        return (kind, payload["parent_id"])
    return (kind, json.dumps(payload, sort_keys=True, default=str))

def reconcile_schedule(candidates, schedule_result):
    """Check a proposed schedule against plans proposed in the same turn."""
    if not schedule_result:
        return True
    blocks = schedule_result["blocks"]
    for candidate in candidates:
        if candidate["kind"] == "academic":
            required = {}
            for b in candidate["payload"]["proposal"]["blocks"]:
                required[b["day"]] = required.get(b["day"], 0) + b["minutes"]
            for day, minutes in required.items():
                allocated = sum((datetime.fromisoformat(b["end"]) - datetime.fromisoformat(b["start"])).total_seconds() / 60
                    for b in blocks if b["area"] == "university" and b["start"][:10] == day)
                if allocated < minutes:
                    return False
        if candidate["kind"] == "fitness":
            days = {b["start"][:10] for b in blocks if b["area"] == "fitness"}
            if any(d["day"] not in days for d in candidate["payload"]["proposal"]["days"]):
                return False
    return True


def allowed(agent, proposal):
    spec = AGENTS[agent]
    if proposal.kind not in spec.kinds:
        raise ValueError("Agent proposed an action outside its responsibility")
    if proposal.kind == "record" and proposal.payload.get("resource") not in spec.records:
        raise ValueError("Agent proposed an unavailable record type")
    if proposal.kind == "task":
        p = proposal.payload
        office = p.get("resource") == "office_tasks" or bool(p.get("project_id"))
        if (agent == "office") != office:
            raise ValueError("Task belongs to a different agent")


def payload_schemas(agent):
    from app.crud import input_schema
    schemas = {"academic": {"limits": StudyLimits.model_json_schema(), "proposal": StudyDraft.model_json_schema(),
                         "parent_id": "optional existing plan ID"},
        "fitness": {"limits": FitnessLimits.model_json_schema(), "proposal": FitnessDraft.model_json_schema(),
                    "parent_id": "optional existing plan ID"},
        "schedule": ScheduleInput.model_json_schema(),
        "record": {"resource_fields": {table: input_schema(table).model_json_schema()
                                       for table in sorted(REFERENCE_RESOURCES)}},
        "task": {"title": "string", "duration_minutes": "positive integer for planning tasks",
                 "status": "open", "project_id": "existing office project ID for office tasks",
                 "task_id": "optional existing task ID", "resource": "planning_tasks or office_tasks"}}
    spec = AGENTS[agent]
    schemas["record"] = {"resource": "one of the following resources", "fields": {
        table: input_schema(table).model_json_schema() for table in sorted(spec.records)}}
    schemas["fact"] = {"operation": "create, update or archive", "record_id": "existing ID for edits",
        "base_revision": "current revision for edits", "values": FactInput.model_json_schema()}
    schemas["goal"] = {"operation": "create, update or archive", "record_id": "existing ID for edits",
        "base_revision": "current revision for edits", "values": GoalInput.model_json_schema()}
    return {kind: schema for kind, schema in schemas.items() if kind in spec.kinds}


def orchestrate(db, user, zone, conversation, prepare, generator=generate):
    """Route, collect read-only reports, validate and synthesize reviewable actions."""
    attempts, trace, questions = [], [], []
    def call(stage, task, instruction, context, validator=None):
        response = generator(task, instruction, context, validate_output=validator)
        attempts.extend({**a, "stage": stage} for a in response["attempts"])
        return response

    route = call("supervisor.route", "agent_route",
        "Route the latest conversation request to only the necessary specialists. "
        "Academic covers study, fitness covers training, office covers professional work, planning covers priorities "
        "and schedules, personal context and goals. Select planning for questions about personal goals or preferences. "
        "Return no agents for general conversation or when clarification alone is needed. "
        "Extract intent and facts, and ask for missing requirements. Available agents: " +
        json.dumps({k: s.responsibility for k, s in AGENTS.items()}),
        {"routing": conversation})
    if route["status"] != "proposed":
        return {"status": "failed", "attempts": attempts}
    decision = route["proposal"]
    latest = next((m.get("text", "") for m in reversed(conversation.get("history", []))
                   if m.get("role") == "user"), "")
    # Preferences mentioned while planning remain conversational context unless
    # the user asks to keep or change a personal fact.
    fact_requested = bool(re.search(
        r"\b(?:remember|forget)\b|\b(?:save|store|record|update|change|correct|set|add)\b"
        r".{0,55}\b(?:preference|fact|routine|constraint|decision|priority|personal context|memory)\b",
        latest, re.IGNORECASE))
    questions.extend(decision["questions"])
    selected = set(decision["agents"])
    reader = ContextReader(db, user, zone)
    reports, candidates, seen, conflicts = {}, [], set(), []
    schedule_result = None
    for agent in AGENTS:  # Planning runs last so it can use specialist findings.
        if agent not in selected:
            continue
        spec = AGENTS[agent]
        context = {"request": conversation, "tools": list(spec.tools), "data": reader.for_agent(agent)}
        if agent == "planning":
            context["specialist_findings"] = reports
            context["candidate_actions"] = candidates
        validated = {}
        validation_errors = []
        def validate_report(report):
            for p in report.proposals:
                if p.kind == "fact" and not fact_requested:
                    continue
                allowed(agent, p)
                key = json.dumps(p.model_dump(mode="json"), sort_keys=True)
                if key not in validated:
                    try:
                        validated[key] = prepare(db, user, p.kind, p.payload)
                    except HTTPException as exc:
                        validation_errors.append(p.title)
                        raise ValueError("Proposal failed domain validation: " + p.title) from exc
        response = call(agent, "agent_report",
            "You are the " + agent + " specialist. Responsibility: " + spec.responsibility + ". "
            "Use only the supplied read tools and existing IDs. Propose changes for review, never claim they were saved. "
            "Ask questions when requirements are missing. Propose prerequisite records first when needed. "
            "Personal context includes confirmed, inferred and unknown information. Respect these distinctions. "
            "Structured memory is inferred context, never a confirmed fact. Prefer current edited memory and confirmed facts "
            "over older conversation text. Ask when sources disagree. "
            "Only propose lasting facts or goals when the user requests a change. Mark new AI facts inferred. "
            "For scheduling, propose inputs and constraints. The deterministic solver assigns times. "
            "Do not invent constraints. Allowed action kinds: " + json.dumps(sorted(spec.kinds)) +
            ". Allowed record resources: " + json.dumps(sorted(spec.records)) +
            ". Payload schemas: " + json.dumps(payload_schemas(agent)), {"agent": context}, validate_report)
        if response["status"] != "proposed":
            trace.append({"agent": agent, "status": "unavailable", "tools": list(spec.tools)})
            if validation_errors:
                questions.append("The " + agent + " proposal needs clearer requirements: " + ", ".join(dict.fromkeys(validation_errors)) + ".")
            else:
                questions.append("The " + agent + " specialist could not complete its review. Please retry.")
            continue
        report = response["proposal"]
        reports[agent] = {"summary": report["summary"], "facts": report["facts"]}
        questions.extend(report["questions"])
        trace.append({"agent": agent, "status": "complete", "tools": list(spec.tools),
                      "summary": report["summary"]})
        for p in report["proposals"]:
            if p["kind"] == "fact" and not fact_requested:
                continue
            try:
                key = json.dumps(p, sort_keys=True)
                payload, preview = validated[key] if key in validated else prepare(db, user, p["kind"], p["payload"])
            except HTTPException:
                questions.append("Please review the missing or conflicting details for " + p["title"] + ".")
                continue
            key = proposal_key({**p, "payload": payload})
            if key in seen:
                conflicts.append("Skipped overlapping proposal: " + p["title"])
                continue
            seen.add(key)
            if p["kind"] == "schedule":
                schedule_result = preview
            candidates.append({**p, "payload": payload, "id": "proposal-" + str(len(candidates) + 1), "agent": agent})

    if not reconcile_schedule(candidates, schedule_result):
        candidates = [p for p in candidates if p["kind"] != "schedule"]
        conflict = "The proposed schedule does not cover the new plans. Approve the plans first, then request a revised schedule."
        questions.append(conflict)
        conflicts.append(conflict)

    # The supervisor can select existing candidates and summarize findings. It cannot create actions.
    valid_ids = {p["id"] for p in candidates}
    def validate_selection(reply):
        if len(set(reply.selected_ids)) != len(reply.selected_ids) or not set(reply.selected_ids) <= valid_ids:
            raise ValueError("Supervisor selected unknown or repeated proposals")
    synthesis = call("supervisor.synthesize", "agent_supervise",
        "Coordinate the specialists. Resolve conflicting recommendations and order only the supplied proposal IDs. "
        "Never invent actions or claim changes were applied. Explain tradeoffs and ask remaining questions. "
        "Consolidate follow-up questions into at most five essential questions, ordered by dependency. "
        "Scheduling is deterministic and proposals require user approval.",
        {"supervision": {"request": conversation, "routing": decision, "reports": reports,
                         "candidates": candidates, "questions": questions, "conflicts": conflicts}}, validate_selection)
    if synthesis["status"] == "proposed":
        final = synthesis["proposal"]
        lookup = {p["id"]: p for p in candidates}
        chosen = [lookup[id] for id in final["selected_ids"]]
        answer = final["answer"]
        if final["questions"]:
            questions = final["questions"] + questions
    else:
        chosen = candidates
        answer = "Review the available specialist proposals below." if chosen else "I could not complete the review. Please try again."
    unique_questions = []
    question_keys = set()
    for question in questions:
        key = " ".join(re.findall(r"\w+", question.casefold()))
        if key and key not in question_keys:
            question_keys.add(key)
            unique_questions.append(question)
    reply = {"answer": answer, "intent": decision["intent"], "modules": list(dict.fromkeys(
        "schedule" if a == "planning" else a for a in decision["agents"])),
        "fields": decision["fields"], "questions": unique_questions[:5],
        "proposals": [{k: p[k] for k in ("kind", "title", "payload", "agent")} for p in chosen]}
    return {"status": "proposed", "proposal": reply, "attempts": attempts,
            "orchestration": {"agents": trace, "conflicts": conflicts,
                              "supervisor": "complete" if synthesis["status"] == "proposed" else "fallback"}}
