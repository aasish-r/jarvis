from datetime import datetime

from pydantic import BaseModel


class LimitationOut(BaseModel):
    id: str
    intent: str
    normalized_intent: str
    capability_key: str | None = None
    count: int
    status: str
    first_seen_at: datetime
    last_seen_at: datetime
    closed_at: datetime | None = None

    model_config = {"from_attributes": True}
