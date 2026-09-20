from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin


class PhysicalFitnessLog(OwnedBase, TimestampMixin):
    __tablename__ = "physical_fitness_logs"
    __table_args__ = (
        UniqueConstraint("source_kind", "source_record_id", name="uq_fitness_logs_source"),
    )

    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    log_type: Mapped[str] = mapped_column(String(50), nullable=False)
    exercise_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_milestone: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    calories_burned: Mapped[float | None] = mapped_column(Float, nullable=True)
    met_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    calorie_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    source_kind: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_record_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    imported_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
