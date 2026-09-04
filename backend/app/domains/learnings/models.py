import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import Base

LEARNING_STATUSES = ("active", "archived")
EVIDENCE_POLARITIES = ("followed", "drifted", "noticed")


class Learning(Base):
    __tablename__ = "learnings"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'archived')",
            name="ck_learnings_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    input_source_id: Mapped[str | None] = mapped_column(
        ForeignKey("input_sources.id"), nullable=True
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    lesson: Mapped[str] = mapped_column(Text, nullable=False)
    trigger_pattern: Mapped[str | None] = mapped_column(Text, nullable=True)
    reframe: Mapped[str | None] = mapped_column(Text, nullable=True)
    jarvis_reminder: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    evidence: Mapped[list["LearningEvidence"]] = relationship(
        back_populates="learning", cascade="all, delete-orphan"
    )


class LearningEvidence(Base):
    __tablename__ = "learning_evidence"
    __table_args__ = (
        CheckConstraint(
            "polarity IN ('followed', 'drifted', 'noticed')",
            name="ck_learning_evidence_polarity",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    learning_id: Mapped[str] = mapped_column(
        ForeignKey("learnings.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    input_source_id: Mapped[str | None] = mapped_column(
        ForeignKey("input_sources.id"), nullable=True
    )
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    polarity: Mapped[str] = mapped_column(String(20), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    learning: Mapped[Learning] = relationship(back_populates="evidence")
