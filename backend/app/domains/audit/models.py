from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin


class AiAuditLog(OwnedBase, TimestampMixin):
    __tablename__ = "ai_audit_logs"

    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    action_type: Mapped[str] = mapped_column(String(50), nullable=False)
    input_summary: Mapped[str] = mapped_column(Text, nullable=False)
    output_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    user_decision: Mapped[str | None] = mapped_column(String(50), nullable=True)
    user_edits: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    model_used: Mapped[str] = mapped_column(String(100), nullable=False)
