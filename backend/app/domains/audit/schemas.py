from datetime import datetime

from pydantic import BaseModel


class AuditResponse(BaseModel):
    id: str
    user_id: str
    source_id: str | None = None
    action_type: str
    input_summary: str
    output_data: dict
    user_decision: str | None = None
    user_edits: dict | None = None
    model_used: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
