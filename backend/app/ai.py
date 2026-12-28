"""Structured AI proposals. This module never writes domain records."""
import json
import logging
import time
from dataclasses import dataclass, replace
from typing import Literal
import httpx
from pydantic import BaseModel, Field
from app.config import get_settings
from app.planning_schemas import StudyDraft, FitnessDraft
from app.schedule_schemas import ScheduleAdvice
from app.analytics_schemas import ReviewSelection

Task = Literal["syllabus", "exam_timetable", "study_plan", "workout", "schedule", "weekly_review", "assistant", "academic_document", "academic_study", "fitness_training", "schedule_advice", "review_selection", "conversation", "agent_route", "agent_report", "agent_supervise", "weekly_challenges", "analytics_report"]


class Topic(BaseModel):
    name: str
    hours: float = Field(ge=0)


class Syllabus(BaseModel):
    subject: str
    topics: list[Topic]


class Exam(BaseModel):
    title: str
    date: str


class ExamTimetable(BaseModel):
    exams: list[Exam]


class StudyItem(BaseModel):
    topic: str
    minutes: int = Field(gt=0)


class StudyPlan(BaseModel):
    sessions: list[StudyItem]


class WorkoutItem(BaseModel):
    exercise: str
    sets: int = Field(gt=0)
    reps: int = Field(gt=0)


class Workout(BaseModel):
    title: str
    exercises: list[WorkoutItem]


class Block(BaseModel):
    title: str
    starts_at: str
    minutes: int = Field(gt=0)


class Schedule(BaseModel):
    blocks: list[Block]


class WeeklyReview(BaseModel):
    summary: str
    suggestions: list[str]

class ChallengeSuggestion(BaseModel):
    area: Literal["academic", "fitness", "office"]
    title: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=240)
    target: int = Field(gt=0)

class ChallengeSuggestions(BaseModel):
    challenges: list[ChallengeSuggestion] = Field(min_length=3, max_length=3)

class ReportSelection(BaseModel):
    finding_ids: list[str] = Field(min_length=1, max_length=8)
    suggestion_ids: list[str] = Field(max_length=6)


class Assistance(BaseModel):
    answer: str

class ExtractedField(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    value: str = Field(max_length=2000)

class ChatProposal(BaseModel):
    kind: Literal["task", "record", "academic", "fitness", "schedule", "fact", "goal"]
    title: str = Field(min_length=1, max_length=160)
    payload: dict

class ConversationReply(BaseModel):
    answer: str = Field(min_length=1)
    intent: str
    modules: list[Literal["office", "academic", "fitness", "schedule", "personal"]]
    fields: list[ExtractedField]
    questions: list[str]
    proposals: list[ChatProposal]

Agent = Literal["academic", "fitness", "office", "planning"]

class RoutingDecision(BaseModel):
    agents: list[Agent] = Field(max_length=4)
    intent: str
    fields: list[ExtractedField] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)

class AgentReport(BaseModel):
    summary: str
    facts: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)
    proposals: list[ChatProposal] = Field(default_factory=list, max_length=8)

class SupervisorReply(BaseModel):
    answer: str = Field(min_length=1)
    selected_ids: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)


class DocumentTopic(BaseModel):
    label: str = Field(min_length=1, max_length=255)
    marks: float | None = Field(default=None, ge=0)
    weightage: str | None = None

class DocumentUnit(BaseModel):
    label: str = Field(min_length=1, max_length=255)
    topics: list[DocumentTopic] = Field(default_factory=list)
    marks: float | None = Field(default=None, ge=0)
    weightage: str | None = None

class DocumentExam(BaseModel):
    label: str = Field(min_length=1, max_length=255)
    date: str | None = None
    marks: float | None = Field(default=None, ge=0)
    weightage: str | None = None

class DocumentSubject(BaseModel):
    label: str = Field(min_length=1, max_length=255)
    units: list[DocumentUnit] = Field(default_factory=list)
    topics: list[DocumentTopic] = Field(default_factory=list)
    exams: list[DocumentExam] = Field(default_factory=list)
    marks: float | None = Field(default=None, ge=0)
    weightage: str | None = None

class AcademicDocument(BaseModel):
    subjects: list[DocumentSubject] = Field(default_factory=list)

SCHEMAS = {"agent_route": RoutingDecision, "agent_report": AgentReport, "agent_supervise": SupervisorReply, "conversation": ConversationReply, "review_selection": ReviewSelection, "schedule_advice": ScheduleAdvice, "academic_study": StudyDraft, "fitness_training": FitnessDraft, "academic_document": AcademicDocument, "syllabus": Syllabus, "exam_timetable": ExamTimetable, "study_plan": StudyPlan,
           "workout": Workout, "schedule": Schedule, "weekly_review": WeeklyReview, "assistant": Assistance}
SCHEMAS["weekly_challenges"] = ChallengeSuggestions
SCHEMAS["analytics_report"] = ReportSelection


@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    tier: int
    cost: float
    latency: float
    structured: bool = True
    tasks: frozenset[str] | None = None
    max_prompt_chars: int = 180000


# Relative estimates for routing. Update when provider pricing or models change.
MODELS = (
    Model("groq", "qwen/qwen3.8-27b", 2, 0.59, 1.0),
    Model("gemini", "gemini-3.1-flash-lite", 2, 0.30, 2.0),
)
COMPLEX = {"conversation", "agent_report", "agent_supervise", "review_selection", "schedule_advice", "academic_study", "fitness_training", "study_plan", "workout", "schedule", "weekly_review"}
CONTEXT_FIELDS = {"review_selection": ("review",), "schedule_advice": ("schedule",), "academic_study": ("planning",), "fitness_training": ("planning",), 
    "weekly_challenges": ("challenge_context",),
    "analytics_report": ("report_context",),
    "academic_document": (), "syllabus": (), "exam_timetable": (), "study_plan": ("subjects", "topics", "exams", "study_sessions"),
    "workout": ("equipment", "exercises", "workouts", "workout_sets", "fitness_metrics", "restrictions"),
    "schedule": ("availability", "commitments", "planning_tasks", "planning_constraints"),
    "weekly_review": ("daily_logs", "activity_events", "weekly_reviews"),
    "assistant": (), "conversation": ("conversation",),
    "agent_route": ("routing",), "agent_report": ("agent",), "agent_supervise": ("supervision",),
}


def select_models(task: Task, available: set[str], complex_request: bool = False):
    tier = 2 if task in COMPLEX or complex_request else 1
    settings = get_settings()
    configured = {"groq": settings.groq_model, "gemini": settings.gemini_model}
    registry = tuple(Model(provider=m.provider, name=m.name, tier=m.tier, cost=m.cost, latency=m.latency,
        structured=m.structured, tasks=frozenset(m.tasks) if m.tasks is not None else None,
        max_prompt_chars=m.max_prompt_chars) for m in settings.ai_models) if settings.ai_models is not None else tuple(
            replace(m, name=configured.get(m.provider, m.name)) for m in MODELS)
    compatible = (m for m in registry
                  if m.provider in available and m.structured and m.tier >= tier
                  and (m.tasks is None or task in m.tasks))
    # Routing favors responsiveness for short classification calls.
    return sorted(compatible, key=(lambda m: (m.latency, m.cost)) if task == "agent_route"
                  else (lambda m: (m.cost, m.latency)))


def relevant_context(task: Task, records: dict):
    """Project already supplied context onto the task's allowed record types."""
    return {key: records[key] for key in CONTEXT_FIELDS[task] if key in records}


def available_providers():
    settings = get_settings()
    return {p for p, key in (("groq", settings.groq_api_key), ("gemini", settings.gemini_api_key)) if key}


def provider_json(response):
    response.raise_for_status()
    content_type = response.headers.get("content-type", "").lower()
    if "application/json" not in content_type and "+json" not in content_type:
        raise ValueError("AI provider returned a non-JSON response")
    return response.json()


def invoke(model: Model, prompt: str, schema: dict):
    if model.provider == "groq":
        response = httpx.post("https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": "Bearer " + get_settings().groq_api_key},
            json={"model": model.name, "messages": [{"role": "user", "content": prompt}],
                  "response_format": {"type": "json_object"}}, timeout=45)
        data = provider_json(response)
        return data["choices"][0]["message"]["content"], data.get("usage", {})
    response = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model.name}:generateContent",
        headers={"x-goog-api-key": get_settings().gemini_api_key},
        json={"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseMimeType": "application/json"}}, timeout=45)
    data = provider_json(response)
    return data["candidates"][0]["content"]["parts"][0]["text"], data.get("usageMetadata", {})


def generate(task: Task, instruction: str, context: dict, transport=invoke, available=None, validate_output=None):
    schema = SCHEMAS[task]
    prompt = ("Return only JSON matching this schema: " + json.dumps(schema.model_json_schema())
              + "\nTask: " + instruction + "\nContext: " + json.dumps(relevant_context(task, context), default=str))
    attempts = []
    for model in select_models(task, available if available is not None else available_providers()):
        start = time.monotonic()
        try:
            if len(prompt) > model.max_prompt_chars:
                raise ValueError("Prompt exceeds model capacity")
            content, usage = transport(model, prompt, schema.model_json_schema())
            result = schema.model_validate_json(content)
            if validate_output:
                validate_output(result)
            attempts.append({"provider": model.provider, "model": model.name, "usage": usage,
                             "latency_ms": round((time.monotonic() - start) * 1000), "error": None})
            return {"status": "proposed", "proposal": result.model_dump(mode="json"), "attempts": attempts}
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            logging.getLogger(__name__).warning("AI provider attempt failed", exc_info=True,
                extra={"provider": model.provider, "model": model.name})
            attempts.append({"provider": model.provider, "model": model.name, "usage": {},
                             "latency_ms": round((time.monotonic() - start) * 1000),
                             "error": type(exc).__name__})
    if not attempts:
        logging.getLogger(__name__).warning("No compatible AI provider is configured for task %s", task)
    return {"status": "failed", "proposal": None, "attempts": attempts}
