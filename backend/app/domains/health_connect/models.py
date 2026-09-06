import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class HealthConnectSync(Base):
    __tablename__ = "health_connect_syncs"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    connected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cursor: Mapped[str | None] = mapped_column(String(255), nullable=True)


class HealthConnectDailyActivity(Base):
    __tablename__ = "health_connect_daily_activity"
    __table_args__ = (
        UniqueConstraint("user_id", "date", name="uq_health_connect_activity_user_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    steps: Mapped[int] = mapped_column(Integer, nullable=False)
    active_calories_burned: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
