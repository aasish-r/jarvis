"""add items to pending_actions

The confirmation card's itemized list (#145): a staged destructive action can
name each affected record alongside its summary.

Revision ID: 2026_10_03_pending_action_items
Revises: 2026_09_26_merge_task_and_notes_heads
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_03_pending_action_items"
down_revision: str | Sequence[str] | None = "2026_09_26_merge_task_and_notes_heads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "pending_actions",
        sa.Column("items", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("pending_actions", "items")
