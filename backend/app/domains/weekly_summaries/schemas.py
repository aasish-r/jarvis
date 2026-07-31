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
    # V3-M3: live-computed; not persisted on the WeeklySummary row.
    # Absent or null when the user has no browser-attention data for the week.
    wellbeing_week: dict | None = None

    model_config = {"from_attributes": True}


class WeeklySummaryPreview(BaseModel):
    week_start: date
    week_end: date
    narrative_preview: str
    generated_at: datetime


class GenerateRequest(BaseModel):
    week_start: date
