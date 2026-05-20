import uuid
from datetime import date, datetime, time
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, Time, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import Base

if TYPE_CHECKING:
    from app.domains.foods.models import MealIngredient


class NutritionLog(Base):
    __tablename__ = "nutrition_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    meal_type: Mapped[str] = mapped_column(String(50), nullable=False)
    meal_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    consumed_at_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    total_kcal: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_protein_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_carbs_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_fat_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_fiber_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    prepared_total_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    consumed_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    water_ml: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_cheat_meal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_skipped: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    ingredients: Mapped[list["MealIngredient"]] = relationship(
        "MealIngredient",
        primaryjoin="NutritionLog.id == foreign(MealIngredient.nutrition_log_id)",
        lazy="select",
        cascade="all, delete-orphan",
    )
