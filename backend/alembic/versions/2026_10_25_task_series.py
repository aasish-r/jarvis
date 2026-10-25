"""add the internal task series anchor (recurring tasks, T2 #240)

One additive revision: create ``task_series`` (the rule + template fields the
user never sees), add the nullable occurrence link ``tasks.series_id`` (FK
``ON DELETE SET NULL``, indexed) and the auto-skip provenance timestamp
``tasks.auto_skipped_at``, and add the plain unique index
``(series_id, scheduled_date)``. That index deliberately counts soft-deleted
rows so a removed occurrence can never be silently re-created by the
materializer. No backfill: existing tasks keep ``series_id``/``auto_skipped_at``
NULL, so every one-off task behaves exactly as before.

Revision ID: 2026_10_25_task_series
Revises: 2026_10_25_password_reset
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_25_task_series"
down_revision: str | Sequence[str] | None = "2026_10_25_password_reset"
branch_labels = None
depends_on = None

SERIES_USER_START_INDEX = "ix_task_series_user_start"
TASKS_SERIES_INDEX = "ix_tasks_series_id"
TASKS_SERIES_DATE_UNIQUE = "uq_tasks_series_scheduled_date"


def upgrade() -> None:
    op.create_table(
        "task_series",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("life_area", sa.String(length=20), nullable=False, server_default="personal"),
        sa.Column("goal_id", sa.String(length=36), nullable=True),
        sa.Column("estimated_minutes", sa.Integer(), nullable=True),
        sa.Column("effort_level", sa.String(length=20), nullable=True),
        sa.Column("effort_category", sa.String(length=50), nullable=True),
        sa.Column("scheduled_time", sa.Time(), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=False, server_default="manual"),
        sa.Column("freq", sa.String(length=20), nullable=False),
        sa.Column("interval", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("dow_mask", sa.String(length=7), nullable=True),
        sa.Column("month_day", sa.Integer(), nullable=True),
        sa.Column("until", sa.Date(), nullable=True),
        sa.Column("count", sa.Integer(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("materialized_through", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["goal_id"], ["goals.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(SERIES_USER_START_INDEX, "task_series", ["user_id", "start_date"])

    with op.batch_alter_table("tasks") as batch:
        batch.add_column(sa.Column("series_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("auto_skipped_at", sa.DateTime(), nullable=True))
        batch.create_foreign_key(
            "fk_tasks_series_id",
            "task_series",
            ["series_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index(TASKS_SERIES_INDEX, "tasks", ["series_id"])
    op.create_index(
        TASKS_SERIES_DATE_UNIQUE,
        "tasks",
        ["series_id", "scheduled_date"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(TASKS_SERIES_DATE_UNIQUE, table_name="tasks")
    op.drop_index(TASKS_SERIES_INDEX, table_name="tasks")
    with op.batch_alter_table("tasks") as batch:
        batch.drop_constraint("fk_tasks_series_id", type_="foreignkey")
        batch.drop_column("auto_skipped_at")
        batch.drop_column("series_id")
    op.drop_index(SERIES_USER_START_INDEX, table_name="task_series")
    op.drop_table("task_series")
