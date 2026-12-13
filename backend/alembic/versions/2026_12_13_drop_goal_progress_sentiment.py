"""drop goal_progress.sentiment: progress notes carry no mood (#578)

Dropping the column deletes the stored 1-5 ratings. The downgrade re-adds the
column with every row at the old default 3.

Revision ID: 2026_12_13_drop_goal_progress_sentiment
Revises: 2026_12_04_message_capability_calls
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_12_13_drop_goal_progress_sentiment"
down_revision: str | Sequence[str] | None = "2026_12_04_message_capability_calls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("goal_progress") as batch_op:
        batch_op.drop_column("sentiment")


def downgrade() -> None:
    with op.batch_alter_table("goal_progress") as batch_op:
        batch_op.add_column(
            sa.Column("sentiment", sa.Integer(), nullable=False, server_default="3")
        )
