from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class DailyReflectionResponse(BaseModel):
    id: str
    date: date
    narrative: str
    reflection_question: str
    push_level_used: int
    # The coach's digest snapshot for this day (#185/#186). Defaulted so rows
    # written before the column existed serialize as an empty digest.
    digest_items: list[dict[str, Any]] = Field(default_factory=list)
    generated_at: datetime

    model_config = {"from_attributes": True}
