"""add planner slot notification state

Revision ID: 2026_08_29_slot_notification_state
Revises: 2026_08_28_task_reference_number
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_08_29_slot_notification_state"
down_revision: str | Sequence[str] | None = "2026_08_28_task_reference_number"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "time_blocks", sa.Column("snooze_count", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("time_blocks", sa.Column("cancellation_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("time_blocks", "cancellation_reason")
    op.drop_column("time_blocks", "snooze_count")
