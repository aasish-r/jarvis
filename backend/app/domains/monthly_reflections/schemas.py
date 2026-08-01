from datetime import date, datetime

from pydantic import BaseModel


class MonthlyReflectionResponse(BaseModel):
    id: str
    month_start: date
    narrative: str
    reflection_question: str
    push_level_used: int
    generated_at: datetime

    model_config = {"from_attributes": True}
