"""add deep health tracker tables

Revision ID: 2026_07_25_deep_health_tracker
Revises: 2026_07_09_user_settings_telegram_chat_unique
Create Date: 2026-07-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_07_25_deep_health_tracker"
down_revision: str | Sequence[str] | None = "2026_07_09_user_settings_telegram_chat_unique"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "health_issues",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("domain", sa.String(16), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("normalized_name", sa.Text(), nullable=False),
        sa.Column("primary_category", sa.String(64), nullable=False),
        sa.Column("merged_into_id", sa.String(36), sa.ForeignKey("health_issues.id")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("domain IN ('physical', 'mental')", name="ck_health_issues_domain"),
    )
    op.create_index(
        "ix_health_issues_user_domain_normalized_name",
        "health_issues",
        ["user_id", "domain", "normalized_name"],
    )

    op.create_table(
        "health_issue_merges",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("source_issue_id", sa.String(36), sa.ForeignKey("health_issues.id"), nullable=False),
        sa.Column(
            "destination_issue_id", sa.String(36), sa.ForeignKey("health_issues.id"), nullable=False
        ),
        sa.Column("destination_name_before", sa.Text(), nullable=False),
        sa.Column("destination_normalized_name_before", sa.Text(), nullable=False),
        sa.Column("destination_category_before", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("reversed_at", sa.DateTime()),
    )

    op.create_table(
        "health_issue_aliases",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("domain", sa.String(16), nullable=False),
        sa.Column("issue_id", sa.String(36), sa.ForeignKey("health_issues.id"), nullable=False),
        sa.Column("merge_id", sa.String(36), sa.ForeignKey("health_issue_merges.id")),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("normalized_name", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("domain IN ('physical', 'mental')", name="ck_health_issue_aliases_domain"),
    )
    op.create_index(
        "ix_health_issue_aliases_user_domain_normalized_name",
        "health_issue_aliases",
        ["user_id", "domain", "normalized_name"],
    )

    op.create_table(
        "health_occurrences",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("issue_id", sa.String(36), sa.ForeignKey("health_issues.id"), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date()),
        sa.Column("time_of_day", sa.Time()),
        sa.Column("duration_text", sa.Text()),
        sa.Column("severity", sa.Integer()),
        sa.Column("body_area", sa.Text()),
        sa.Column("impact", sa.Text()),
        sa.Column("accompanying", sa.Text()),
        sa.Column("user_context", sa.Text()),
        sa.Column("things_tried", sa.Text()),
        sa.Column("reported_response", sa.Text()),
        sa.Column("note", sa.Text()),
        sa.Column("source_type", sa.String(16), nullable=False),
        sa.Column("source_journal_id", sa.String(36), sa.ForeignKey("input_sources.id")),
        sa.Column("source_suggestion_id", sa.String(36), sa.ForeignKey("suggestions.id"), unique=True),
        sa.Column("source_excerpt", sa.Text()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "source_type IN ('direct', 'journal')", name="ck_health_occurrences_source_type"
        ),
        sa.CheckConstraint("severity BETWEEN 1 AND 10", name="ck_health_occurrences_severity"),
        sa.CheckConstraint("end_date IS NULL OR end_date >= start_date", name="ck_health_occurrences_range"),
    )
    op.create_index(
        "ix_health_occurrences_user_issue_start_date",
        "health_occurrences",
        ["user_id", "issue_id", "start_date"],
    )

    op.create_table(
        "health_occurrence_attachments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "occurrence_id",
            sa.String(36),
            sa.ForeignKey("health_occurrences.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("attachment_id", sa.String(36), sa.ForeignKey("comment_attachments.id"), unique=True),
        sa.Column("caption", sa.Text()),
        sa.Column("body_area_note", sa.Text()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "menstrual_bleed_days",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("flow", sa.String(16), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("flow IN ('spotting', 'light', 'medium', 'heavy')", name="ck_bleed_days_flow"),
        sa.UniqueConstraint("user_id", "date", name="uq_menstrual_bleed_days_user_date"),
    )
    op.create_index(
        "ix_menstrual_bleed_days_user_date", "menstrual_bleed_days", ["user_id", "date"]
    )

    op.create_table(
        "visit_briefs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("domain", sa.String(16), nullable=False),
        sa.Column("title", sa.Text()),
        sa.Column("appointment_date", sa.Date()),
        sa.Column("date_from", sa.Date(), nullable=False),
        sa.Column("date_to", sa.Date(), nullable=False),
        sa.Column("issue_ids", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("include_period_overlap", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("include_interventions", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("include_excerpts", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("excerpt_occurrence_ids", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("image_attachment_ids", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("help_note", sa.Text()),
        sa.Column("content_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("domain IN ('physical', 'mental')", name="ck_visit_briefs_domain"),
        sa.CheckConstraint("date_to >= date_from", name="ck_visit_briefs_range"),
    )
    op.create_index("ix_visit_briefs_user_domain_created_at", "visit_briefs", ["user_id", "domain", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_visit_briefs_user_domain_created_at", table_name="visit_briefs")
    op.drop_table("visit_briefs")
    op.drop_index("ix_menstrual_bleed_days_user_date", table_name="menstrual_bleed_days")
    op.drop_table("menstrual_bleed_days")
    op.drop_table("health_occurrence_attachments")
    op.drop_index("ix_health_occurrences_user_issue_start_date", table_name="health_occurrences")
    op.drop_table("health_occurrences")
    op.drop_index("ix_health_issue_aliases_user_domain_normalized_name", table_name="health_issue_aliases")
    op.drop_table("health_issue_aliases")
    op.drop_table("health_issue_merges")
    op.drop_index("ix_health_issues_user_domain_normalized_name", table_name="health_issues")
    op.drop_table("health_issues")
