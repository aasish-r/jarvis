from datetime import date

from sqlalchemy import Date, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin


class WeightLog(OwnedBase, TimestampMixin):
    __tablename__ = "weight_logs"

    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
