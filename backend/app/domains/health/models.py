import uuid
from datetime import date, datetime, time
from typing import Literal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import Base, User


class HealthIssue(Base):
    __tablename__ = "health_issues"
    __table_args__ = (
        CheckConstraint("domain IN ('physical', 'mental')", name="ck_health_issues_domain"),
        Index(
            "ix_health_issues_user_domain_normalized_name", "user_id", "domain", "normalized_name"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    domain: Mapped[str] = mapped_column(String(16), nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_name: Mapped[str] = mapped_column(Text, nullable=False)
    primary_category: Mapped[str] = mapped_column(String(64), nullable=False)
    merged_into_id: Mapped[str | None] = mapped_column(
        ForeignKey("health_issues.id"), nullable=True
    )
    status: Mapped[Literal["open", "resolved"]] = mapped_column(
        String(16), nullable=False, default="open", server_default="open"
    )
    resolved_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    occurrences: Mapped[list["HealthOccurrence"]] = relationship(back_populates="issue")

    def __init__(self, **kwargs: object) -> None:
        kwargs.setdefault("status", "open")
        super().__init__(**kwargs)


class HealthIssueAlias(Base):
    __tablename__ = "health_issue_aliases"
    __table_args__ = (
        CheckConstraint("domain IN ('physical', 'mental')", name="ck_health_issue_aliases_domain"),
        Index(
            "ix_health_issue_aliases_user_domain_normalized_name",
            "user_id",
            "domain",
            "normalized_name",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    domain: Mapped[str] = mapped_column(String(16), nullable=False)
    issue_id: Mapped[str] = mapped_column(ForeignKey("health_issues.id"), nullable=False)
    merge_id: Mapped[str | None] = mapped_column(
        ForeignKey("health_issue_merges.id"), nullable=True
    )
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_name: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class HealthOccurrence(Base):
    __tablename__ = "health_occurrences"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('direct', 'journal')", name="ck_health_occurrences_source_type"
        ),
        CheckConstraint("severity BETWEEN 1 AND 10", name="ck_health_occurrences_severity"),
        CheckConstraint(
            "end_date IS NULL OR end_date >= start_date", name="ck_health_occurrences_range"
        ),
        Index("ix_health_occurrences_user_issue_start_date", "user_id", "issue_id", "start_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    recorded_by_user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
        default=lambda context: context.get_current_parameters()["user_id"],
    )
    issue_id: Mapped[str] = mapped_column(ForeignKey("health_issues.id"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    time_of_day: Mapped[time | None] = mapped_column(nullable=True)
    duration_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    body_area: Mapped[str | None] = mapped_column(Text, nullable=True)
    impact: Mapped[str | None] = mapped_column(Text, nullable=True)
    accompanying: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    things_tried: Mapped[str | None] = mapped_column(Text, nullable=True)
    reported_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_journal_id: Mapped[str | None] = mapped_column(
        ForeignKey("input_sources.id"), nullable=True
    )
    source_suggestion_id: Mapped[str | None] = mapped_column(
        ForeignKey("suggestions.id"), nullable=True, unique=True
    )
    source_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    issue: Mapped[HealthIssue] = relationship(back_populates="occurrences")
    recorded_by: Mapped["User"] = relationship(foreign_keys=[recorded_by_user_id])
    attachments: Mapped[list["HealthOccurrenceAttachment"]] = relationship(
        back_populates="occurrence", cascade="all, delete-orphan"
    )


class HealthProfileAccess(Base):
    __tablename__ = "health_profile_access"
    __table_args__ = (
        CheckConstraint(
            "role IN ('viewer', 'contributor', 'manager')", name="ck_health_profile_access_role"
        ),
        CheckConstraint("status IN ('pending', 'active')", name="ck_health_profile_access_status"),
        CheckConstraint(
            "period_role IN ('none', 'viewer', 'contributor', 'manager')",
            name="ck_health_profile_access_period_role",
        ),
        UniqueConstraint("owner_user_id", "member_user_id", name="uq_health_profile_access_member"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    member_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    period_role: Mapped[str] = mapped_column(
        String(16), nullable=False, default="none", server_default="none"
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    invited_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class HealthIssueMerge(Base):
    __tablename__ = "health_issue_merges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_issue_id: Mapped[str] = mapped_column(ForeignKey("health_issues.id"), nullable=False)
    destination_issue_id: Mapped[str] = mapped_column(
        ForeignKey("health_issues.id"), nullable=False
    )
    destination_name_before: Mapped[str] = mapped_column(Text, nullable=False)
    destination_normalized_name_before: Mapped[str] = mapped_column(Text, nullable=False)
    destination_category_before: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    source_issue: Mapped[HealthIssue] = relationship(foreign_keys=[source_issue_id])
    destination_issue: Mapped[HealthIssue] = relationship(foreign_keys=[destination_issue_id])


class HealthOccurrenceAttachment(Base):
    __tablename__ = "health_occurrence_attachments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    occurrence_id: Mapped[str] = mapped_column(
        ForeignKey("health_occurrences.id", ondelete="CASCADE"), nullable=False
    )
    attachment_id: Mapped[str] = mapped_column(
        ForeignKey("comment_attachments.id"), nullable=False, unique=True
    )
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_area_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    occurrence: Mapped[HealthOccurrence] = relationship(back_populates="attachments")


class MenstrualBleedDay(Base):
    __tablename__ = "menstrual_bleed_days"
    __table_args__ = (
        CheckConstraint(
            "flow IN ('spotting', 'light', 'medium', 'heavy')", name="ck_bleed_days_flow"
        ),
        UniqueConstraint("user_id", "date", name="uq_menstrual_bleed_days_user_date"),
        Index("ix_menstrual_bleed_days_user_date", "user_id", "date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    recorded_by_user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
        default=lambda context: context.get_current_parameters()["user_id"],
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    flow: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class MenstrualCycle(Base):
    __tablename__ = "menstrual_cycles"
    __table_args__ = (
        CheckConstraint(
            "end_date IS NULL OR end_date >= start_date", name="ck_menstrual_cycles_range"
        ),
        UniqueConstraint("user_id", "start_date", name="uq_menstrual_cycles_user_start"),
        Index("ix_menstrual_cycles_user_start", "user_id", "start_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    recorded_by_user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
        default=lambda context: context.get_current_parameters()["user_id"],
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class VisitBrief(Base):
    __tablename__ = "visit_briefs"
    __table_args__ = (
        CheckConstraint(
            "domain IN ('physical', 'mental', 'combined')", name="ck_visit_briefs_domain"
        ),
        CheckConstraint("date_to >= date_from", name="ck_visit_briefs_range"),
        Index("ix_visit_briefs_user_domain_created_at", "user_id", "domain", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    domain: Mapped[Literal["physical", "mental", "combined"]] = mapped_column(
        String(16), nullable=False
    )
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    appointment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_from: Mapped[date] = mapped_column(Date, nullable=False)
    date_to: Mapped[date] = mapped_column(Date, nullable=False)
    issue_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    include_period_overlap: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    include_interventions: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    include_excerpts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    excerpt_occurrence_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    image_attachment_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    help_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
