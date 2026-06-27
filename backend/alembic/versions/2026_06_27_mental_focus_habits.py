"""add mental focus habits

Revision ID: mental_focus_habits
Revises: 2026_05_27_task_sort_rank
Create Date: 2026-06-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "mental_focus_habits"
down_revision: str | Sequence[str] | None = "2026_05_27_task_sort_rank"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mental_focus_habits",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("match_keywords", sa.JSON(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_rank", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_mental_focus_habits_user_rank",
        "mental_focus_habits",
        ["user_id", "sort_rank"],
    )

    op.create_table(
        "mental_focus_habit_completions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "habit_id",
            sa.String(36),
            sa.ForeignKey("mental_focus_habits.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="done"),
        sa.Column("source", sa.String(20), nullable=False, server_default="manual"),
        sa.Column("source_id", sa.String(36), sa.ForeignKey("input_sources.id"), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "user_id", "habit_id", "date", name="uq_mental_focus_habit_completion_day"
        ),
    )
    op.create_index(
        "ix_mental_focus_habit_completions_user_date",
        "mental_focus_habit_completions",
        ["user_id", "date"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_mental_focus_habit_completions_user_date",
        table_name="mental_focus_habit_completions",
    )
    op.drop_table("mental_focus_habit_completions")
    op.drop_index("ix_mental_focus_habits_user_rank", table_name="mental_focus_habits")
    op.drop_table("mental_focus_habits")
