from typing import Literal
from pydantic import BaseModel, Field
from datetime import date

class ReviewSelection(BaseModel):
    suggestion_ids: list[str] = Field(max_length=8)

class ReviewRequest(BaseModel):
    user_id: int = Field(gt=0)
    week: date
    timezone: str = "UTC"
    use_ai: bool = True

class ReviewEdit(BaseModel):
    user_id: int = Field(gt=0)
    suggestion_ids: list[str] = Field(min_length=1, max_length=8)

class ReviewDecision(BaseModel):
    user_id: int = Field(gt=0)
    confirmed: bool = False
