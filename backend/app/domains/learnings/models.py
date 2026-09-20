from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, String, Text
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import OwnedBase, TimestampMixin

LEARNING_STATUSES = ("active", "archived")
EVIDENCE_POLARITIES = ("followed", "drifted", "noticed")


class Learning(OwnedBase, TimestampMixin):
    __tablename__ = "learnings"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'archived')",
            name="ck_learnings_status",
        ),
    )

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

    evidence: Mapped[list["LearningEvidence"]] = relationship(
        back_populates="learning", cascade="all, delete-orphan"
    )


class LearningEvidence(OwnedBase):
    __tablename__ = "learning_evidence"
    __table_args__ = (
        CheckConstraint(
            "polarity IN ('followed', 'drifted', 'noticed')",
            name="ck_learning_evidence_polarity",
        ),
    )

    learning_id: Mapped[str] = mapped_column(
        ForeignKey("learnings.id", ondelete="CASCADE"), nullable=False
    )
    input_source_id: Mapped[str | None] = mapped_column(
        ForeignKey("input_sources.id"), nullable=True
    )
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    polarity: Mapped[str] = mapped_column(String(20), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)

    learning: Mapped[Learning] = relationship(back_populates="evidence")
