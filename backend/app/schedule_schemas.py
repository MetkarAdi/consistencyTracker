"""Local-time scheduling inputs and versioned schedule proposals."""
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Literal
from pydantic import BaseModel, Field, model_validator

class Window(BaseModel):
    start: datetime
    end: datetime
    @model_validator(mode="after")
    def valid(self):
        if self.start.tzinfo or self.end.tzinfo or self.end <= self.start:
            raise ValueError("Use increasing local times without offsets")
        if any(d.minute % 5 or d.second or d.microsecond for d in (self.start, self.end)):
            raise ValueError("Times must use five-minute increments")
        return self

Area = Literal["office", "university", "fitness", "personal", "rest"]

class ScheduleItem(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=160)
    area: Area
    minutes: int = Field(ge=5, le=1440, multiple_of=5)
    priority: int = Field(default=3, ge=1, le=5)
    fixed_start: datetime | None = None
    deadline: datetime | None = None
    windows: list[Window] = Field(default_factory=list, max_length=30)
    preferred: list[Window] = Field(default_factory=list, max_length=30)
    required: bool = True
    recovery_minutes: int = Field(default=0, ge=0, le=240, multiple_of=5)
    @model_validator(mode="after")
    def times(self):
        for d in (self.fixed_start, self.deadline):
            if d and (d.tzinfo or d.minute % 5 or d.second or d.microsecond):
                raise ValueError("Use local five-minute timestamps without offsets")
        return self

class ScheduleInput(BaseModel):
    user_id: int = Field(gt=0)
    timezone: str = "UTC"
    horizon: Window
    availability: list[Window] = Field(min_length=1, max_length=60)
    items: list[ScheduleItem] = Field(min_length=1, max_length=60)
    movable_fixed_ids: list[str] = Field(default_factory=list)
    daily_flexible_minutes: int = Field(default=360, ge=0, le=960, multiple_of=5)
    ai_advice: bool = False

    @model_validator(mode="after")
    def valid(self):
        try:
            zone = ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown time zone") from exc
        if self.horizon.end - self.horizon.start > __import__("datetime").timedelta(days=14):
            raise ValueError("Horizon cannot exceed 14 days")
        # Wall-clock scheduling is unambiguous only when the offset stays constant.
        from datetime import timedelta
        d = self.horizon.start
        offset = d.replace(tzinfo=zone).utcoffset()
        while d <= self.horizon.end:
            if d.replace(tzinfo=zone).utcoffset() != offset:
                raise ValueError("Split horizons at daylight-saving transitions")
            d += timedelta(minutes=30)
        ids = [i.id for i in self.items]
        if len(set(ids)) != len(ids):
            raise ValueError("Item IDs must be unique")
        fixed = {i.id for i in self.items if i.fixed_start}
        if not set(self.movable_fixed_ids) <= fixed:
            raise ValueError("Move permission must refer to fixed items")
        for i in self.items:
            if i.fixed_start and not (self.horizon.start <= i.fixed_start and
                i.fixed_start + timedelta(minutes=i.minutes + i.recovery_minutes) <= self.horizon.end):
                raise ValueError("Fixed commitments must fit within the horizon")
        return self

class Placement(BaseModel):
    id: str
    start: datetime

class ScheduleEdit(BaseModel):
    user_id: int = Field(gt=0)
    placements: list[Placement]

class Decision(BaseModel):
    user_id: int = Field(gt=0)
    confirmed: bool = False
    acknowledge_unplanned: bool = False

class Actual(BaseModel):
    user_id: int = Field(gt=0)
    version_id: int
    item_id: str
    actual_minutes: int = Field(ge=0, le=1440, multiple_of=5)
    complete: bool

class Replan(BaseModel):
    user_id: int = Field(gt=0)
    from_time: datetime

class AdviceItem(BaseModel):
    id: str
    priority: int = Field(ge=1, le=5)
    explanation: str = Field(min_length=1)

class ScheduleAdvice(BaseModel):
    items: list[AdviceItem]
    explanation: str

class SeedRequest(BaseModel):
    user_id: int = Field(gt=0)
    timezone: str
    horizon: Window
