import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class Guideline(Base):
    __tablename__ = "guidelines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    # Existing rows may still carry old kinds, but the UI now writes generic text guidelines.
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    is_hard: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dow_mask: Mapped[str] = mapped_column(String(7), nullable=False, default="MTWTFSS")
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="active")
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    @property
    def text(self) -> str:
        return str((self.params or {}).get("text", ""))
