"""add reflect learnings

Revision ID: reflect_learnings_20260701
Revises: add_life_area_and_goal_parent_20260701
Create Date: 2026-07-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "reflect_learnings_20260701"
down_revision: str | Sequence[str] | None = "add_life_area_and_goal_parent_20260701"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "learnings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("lesson", sa.Text(), nullable=False),
        sa.Column("trigger_pattern", sa.Text(), nullable=True),
        sa.Column("reframe", sa.Text(), nullable=True),
        sa.Column("jarvis_reminder", sa.Text(), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('active', 'archived')", name="ck_learnings_status"),
    )
    op.create_index("ix_learnings_user_status", "learnings", ["user_id", "status"])

    op.create_table(
        "learning_evidence",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "learning_id",
            sa.String(36),
            sa.ForeignKey("learnings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("input_source_id", sa.String(36), sa.ForeignKey("input_sources.id"), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("polarity", sa.String(20), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "polarity IN ('followed', 'drifted', 'noticed')",
            name="ck_learning_evidence_polarity",
        ),
    )
    op.create_index(
        "ix_learning_evidence_user_learning_date",
        "learning_evidence",
        ["user_id", "learning_id", "occurred_on"],
    )


def downgrade() -> None:
    op.drop_index("ix_learning_evidence_user_learning_date", table_name="learning_evidence")
    op.drop_table("learning_evidence")
    op.drop_index("ix_learnings_user_status", table_name="learnings")
    op.drop_table("learnings")
