"""Structured AI proposals. This module never writes domain records."""
import json
import time
from dataclasses import dataclass
from typing import Literal
import httpx
from pydantic import BaseModel, Field
from app.config import get_settings
from app.planning_schemas import StudyDraft, FitnessDraft
from app.schedule_schemas import ScheduleAdvice
from app.analytics_schemas import ReviewSelection

Task = Literal["syllabus", "exam_timetable", "study_plan", "workout", "schedule", "weekly_review", "assistant", "academic_document", "academic_study", "fitness_training", "schedule_advice", "review_selection"]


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


class Assistance(BaseModel):
    answer: str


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

SCHEMAS = {"review_selection": ReviewSelection, "schedule_advice": ScheduleAdvice, "academic_study": StudyDraft, "fitness_training": FitnessDraft, "academic_document": AcademicDocument, "syllabus": Syllabus, "exam_timetable": ExamTimetable, "study_plan": StudyPlan,
           "workout": Workout, "schedule": Schedule, "weekly_review": WeeklyReview, "assistant": Assistance}


@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    tier: int
    cost: float
    latency: float
    structured: bool = True


# Relative estimates for routing. Update when provider pricing or models change.
MODELS = (
    Model("groq", "qwen/qwen3.8-27b", 2, 0.59, 1.0),
    Model("gemini", "gemini-3.1-flash-lite", 2, 0.30, 2.0),
)
COMPLEX = {"review_selection", "schedule_advice", "academic_study", "fitness_training", "study_plan", "workout", "schedule", "weekly_review"}
CONTEXT_FIELDS = {"review_selection": ("review",), "schedule_advice": ("schedule",), "academic_study": ("planning",), "fitness_training": ("planning",), 
    "academic_document": (), "syllabus": (), "exam_timetable": (), "study_plan": ("subjects", "topics", "exams", "study_sessions"),
    "workout": ("equipment", "exercises", "workouts", "workout_sets", "fitness_metrics", "restrictions"),
    "schedule": ("availability", "commitments", "planning_tasks", "planning_constraints"),
    "weekly_review": ("daily_logs", "activity_events", "weekly_reviews"),
    "assistant": (),
}


def select_models(task: Task, available: set[str], complex_request: bool = False):
    tier = 2 if task in COMPLEX or complex_request else 1
    return sorted((m for m in MODELS if m.provider in available and m.structured and m.tier >= tier),
                  key=lambda m: (m.cost, m.latency))


def relevant_context(task: Task, records: dict):
    """Project already supplied context onto the task's allowed record types."""
    return {key: records[key] for key in CONTEXT_FIELDS[task] if key in records}


def available_providers():
    settings = get_settings()
    return {p for p, key in (("groq", settings.groq_api_key), ("gemini", settings.gemini_api_key)) if key}


def invoke(model: Model, prompt: str, schema: dict):
    if model.provider == "groq":
        response = httpx.post("https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": "Bearer " + get_settings().groq_api_key},
            json={"model": model.name, "messages": [{"role": "user", "content": prompt}],
                  "response_format": {"type": "json_object"}}, timeout=45)
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"], data.get("usage", {})
    response = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model.name}:generateContent",
        headers={"x-goog-api-key": get_settings().gemini_api_key},
        json={"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseMimeType": "application/json"}}, timeout=45)
    response.raise_for_status()
    data = response.json()
    return data["candidates"][0]["content"]["parts"][0]["text"], data.get("usageMetadata", {})


def generate(task: Task, instruction: str, context: dict, transport=invoke, available=None):
    schema = SCHEMAS[task]
    prompt = ("Return only JSON matching this schema: " + json.dumps(schema.model_json_schema())
              + "\nTask: " + instruction + "\nContext: " + json.dumps(relevant_context(task, context), default=str))
    attempts = []
    for model in select_models(task, available if available is not None else available_providers()):
        start = time.monotonic()
        try:
            content, usage = transport(model, prompt, schema.model_json_schema())
            result = schema.model_validate_json(content)
            attempts.append({"provider": model.provider, "model": model.name, "usage": usage,
                             "latency_ms": round((time.monotonic() - start) * 1000), "error": None})
            return {"status": "proposed", "proposal": result.model_dump(mode="json"), "attempts": attempts}
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            attempts.append({"provider": model.provider, "model": model.name, "usage": {},
                             "latency_ms": round((time.monotonic() - start) * 1000),
                             "error": type(exc).__name__})
    return {"status": "failed", "proposal": None, "attempts": attempts}
