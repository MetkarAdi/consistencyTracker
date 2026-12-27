from datetime import date as Date, time as Time
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator

class ActivityPayload(BaseModel):
    area: Literal["office", "university", "fitness", "personal"]
    day: Date
    minutes: int = Field(ge=1, le=1440)
    mode: Literal["general", "learning", "practice", "revision"] = "general"
    note: str = Field(default="", max_length=1000)
    topic_id: int | None = Field(default=None, gt=0)

class ReminderPayload(BaseModel):
    category: Literal["study", "gym", "exams", "office", "weekly_reviews"]
    title: str = Field(min_length=1, max_length=160)
    at: Time
    weekdays: list[int] = Field(min_length=1, max_length=7)
    date: Date | None = None
    enabled: bool = True
    @model_validator(mode="after")
    def valid(self):
        if self.at.tzinfo or self.at.second or self.at.microsecond or any(d < 0 or d > 6 for d in self.weekdays):
            raise ValueError("Use local minutes and weekdays 0–6")
        return self

class Operation(BaseModel):
    operation_id: UUID
    entity_id: UUID
    kind: Literal["activity", "reminder"]
    base_revision: int = Field(ge=0)
    payload: dict
    @model_validator(mode="after")
    def validate_payload(self):
        model = ActivityPayload if self.kind == "activity" else ReminderPayload
        self.payload = model.model_validate(self.payload).model_dump(mode="json")
        return self

class Push(BaseModel):
    user_id: int = Field(gt=0)
    operations: list[Operation] = Field(min_length=1, max_length=100)
