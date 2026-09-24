"""add deleted_at to tasks

Revision ID: 2026_09_25_task_deleted_at
Revises: 2026_09_20_ideas_tables
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_25_task_deleted_at"
down_revision: str | Sequence[str] | None = "2026_09_20_ideas_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("deleted_at", sa.DateTime(), nullable=True))
    op.create_index("ix_tasks_deleted_at", "tasks", ["deleted_at"])


def downgrade() -> None:
    op.drop_index("ix_tasks_deleted_at", table_name="tasks")
    op.drop_column("tasks", "deleted_at")
