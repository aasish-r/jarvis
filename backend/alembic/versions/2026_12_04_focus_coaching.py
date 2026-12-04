"""Focus coaching (#557): drop focus habits, add the focus pause, per-item pause switch.

* Drops ``mental_focus_habit_completions`` and ``mental_focus_habits`` with their
  data (owner-approved, no export). Focus habits were a second meaning of the
  glossary's **Habit**.
* Creates ``mental_focus_pauses``: one row per pause shown while a focus block
  was running (outcome, answer, its theme in the owner's words, an optional
  coaching reason and the reply shown). It hangs off the paired device
  (``ON DELETE CASCADE``) so the wellbeing wipe deletes it with the device, and
  off the interrupted focus block (``ON DELETE SET NULL``).
* Adds ``wellbeing_tracked_domains.pause_enabled`` (default true). "Used for work"
  is the existing category ``professional``, which never pauses: no new column.

The downgrade recreates the habit tables empty (deleted habits do not return),
drops the pause table and the column.

Revision ID: 2026_12_04_focus_coaching
Revises: 2026_12_02_health_page
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_12_04_focus_coaching"
down_revision: str | Sequence[str] | None = "2026_12_02_health_page"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index(
        "ix_mental_focus_habit_completions_user_date",
        table_name="mental_focus_habit_completions",
    )
    op.drop_table("mental_focus_habit_completions")
    op.drop_index("ix_mental_focus_habits_user_rank", table_name="mental_focus_habits")
    op.drop_table("mental_focus_habits")

    op.create_table(
        "mental_focus_pauses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "device_id",
            sa.String(36),
            sa.ForeignKey("wellbeing_devices.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("app_package", sa.String(255), nullable=True),
        sa.Column("domain", sa.String(255), nullable=True),
        sa.Column(
            "time_block_id",
            sa.String(36),
            sa.ForeignKey("time_blocks.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("theme", sa.String(120), nullable=True),
        sa.Column("reason", sa.String(32), nullable=True),
        sa.Column("reply_headline", sa.Text(), nullable=True),
        sa.Column("reply_body", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_mental_focus_pauses_user_occurred",
        "mental_focus_pauses",
        ["user_id", "occurred_at"],
    )
    op.create_index(
        "ix_mental_focus_pauses_user_theme",
        "mental_focus_pauses",
        ["user_id", "theme"],
    )

    with op.batch_alter_table("wellbeing_tracked_domains") as batch:
        batch.add_column(
            sa.Column("pause_enabled", sa.Boolean(), nullable=False, server_default=sa.true())
        )


def downgrade() -> None:
    """Drop the pause table and column; recreate the habit tables empty."""
    with op.batch_alter_table("wellbeing_tracked_domains") as batch:
        batch.drop_column("pause_enabled")

    op.drop_index("ix_mental_focus_pauses_user_theme", table_name="mental_focus_pauses")
    op.drop_index("ix_mental_focus_pauses_user_occurred", table_name="mental_focus_pauses")
    op.drop_table("mental_focus_pauses")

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
