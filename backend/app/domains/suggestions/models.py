from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase


class Suggestion(OwnedBase):
    __tablename__ = "suggestions"

    input_source_id: Mapped[str | None] = mapped_column(
        ForeignKey("input_sources.id"), nullable=True
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    parsed_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    goal_id: Mapped[str | None] = mapped_column(ForeignKey("goals.id"), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
