"""soft delete for health conditions, goals, goal progress notes and notes (#576)

A delete stamps ``deleted_at`` and every list hides the row; Undo clears it, so
the row keeps its episodes, linked tasks, comments and attachments. There is no
purge job. The downgrade drops the columns, which makes every soft-deleted row
visible again.

Revision ID: 2026_12_14_soft_delete_health_goals_notes
Revises: 2026_12_13_drop_goal_progress_sentiment
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_12_14_soft_delete_health_goals_notes"
down_revision: str | Sequence[str] | None = "2026_12_13_drop_goal_progress_sentiment"
branch_labels = None
depends_on = None

TABLES = ("health_issues", "goals", "goal_progress", "notes")


def upgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_column("deleted_at")
