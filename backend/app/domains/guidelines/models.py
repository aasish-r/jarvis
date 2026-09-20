from sqlalchemy import Boolean, String
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin


class Guideline(OwnedBase, TimestampMixin):
    __tablename__ = "guidelines"

    # Existing rows may still carry old kinds, but the UI now writes generic text guidelines.
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    is_hard: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dow_mask: Mapped[str] = mapped_column(String(7), nullable=False, default="MTWTFSS")
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="active")
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    @property
    def text(self) -> str:
        return str((self.params or {}).get("text", ""))
