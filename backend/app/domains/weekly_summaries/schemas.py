from datetime import date, datetime

from pydantic import BaseModel


class WeeklySummaryResponse(BaseModel):
    id: str
    week_start: date
    narrative: str
    patterns: list[dict]
    wins: list[str] | None
    promises: list[dict]
    reflection_question: str
    push_level_used: int
    generated_at: datetime

    model_config = {"from_attributes": True}


class GenerateRequest(BaseModel):
    week_start: date
