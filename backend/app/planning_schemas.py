from datetime import date
from typing import Literal
from pydantic import BaseModel, Field, model_validator

class StudyBlock(BaseModel):
    topic_id: int
    day: date
    minutes: int = Field(ge=10, le=45)
    mode: Literal["learning", "confidence", "practice", "revision"]
    explanation: str = Field(min_length=1)

class StudyDraft(BaseModel):
    explanation: str = Field(min_length=1)
    blocks: list[StudyBlock] = Field(min_length=1, max_length=100)

class ExerciseBlock(BaseModel):
    exercise_id: int
    sets: int = Field(ge=1, le=4)
    reps: int = Field(ge=1, le=30)
    load_kg: float | None = Field(default=None, ge=0)
    target_rpe: float = Field(ge=1, le=8)
    explanation: str = Field(min_length=1)

class TrainingDay(BaseModel):
    day: date
    exercises: list[ExerciseBlock] = Field(min_length=1, max_length=8)
    explanation: str = Field(min_length=1)

class FitnessDraft(BaseModel):
    explanation: str = Field(min_length=1)
    days: list[TrainingDay] = Field(min_length=1, max_length=7)

class StudyLimits(BaseModel):
    minutes_by_day: dict[date, int]
    @model_validator(mode="after")
    def ranges(self):
        if not self.minutes_by_day or len(self.minutes_by_day) > 31 or any(
            n < 0 or n > 180 for n in self.minutes_by_day.values()
        ):
            raise ValueError("Provide up to 31 days with 0–180 available minutes per day")
        return self

class FitnessLimits(BaseModel):
    days: list[date] = Field(min_length=1, max_length=7)
    allowed_exercise_ids: list[int] = Field(min_length=1)
    max_minutes: int = Field(default=45, ge=15, le=60)
    experience: Literal["beginner", "intermediate", "advanced"] = "beginner"
    goals: str = Field(min_length=1, max_length=1000)
    preferences: str = Field(default="", max_length=1000)
    restrictions_reviewed: bool = False

class PlanRequest(BaseModel):
    user_id: int = Field(gt=0)
    kind: Literal["academic", "fitness"]
    parent_id: int | None = None
    study: StudyLimits | None = None
    fitness: FitnessLimits | None = None

class EditRequest(BaseModel):
    user_id: int = Field(gt=0)
    proposal: dict

class ApprovalRequest(BaseModel):
    user_id: int = Field(gt=0)
    approved: bool = False

class LearningEvent(BaseModel):
    user_id: int = Field(gt=0)
    topic_id: int
    day: date
    mode: Literal["learning", "confidence", "practice", "revision"]
    minutes: int = Field(ge=0, le=1440)
    confidence: int | None = Field(default=None, ge=1, le=5)
    difficulty: int | None = Field(default=None, ge=1, le=5)
    status: Literal["not_started", "in_progress", "complete"]

class SetResult(BaseModel):
    exercise_id: int
    set_number: int = Field(ge=1, le=20)
    reps: int = Field(ge=0, le=100)
    load_kg: float | None = Field(default=None, ge=0)
    rpe: float | None = Field(default=None, ge=1, le=10)

class TrainingEvent(BaseModel):
    user_id: int = Field(gt=0)
    day: date
    attended: bool
    recovery: int | None = Field(default=None, ge=1, le=5)
    notes: str = Field(default="", max_length=1000)
    sets: list[SetResult] = Field(default_factory=list, max_length=100)
