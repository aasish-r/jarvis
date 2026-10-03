"""add attachments to messages

Revision ID: 2026_10_03_message_attachments
Revises: 2026_10_03_pending_action_items
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_03_message_attachments"
down_revision: str | Sequence[str] | None = "2026_10_03_pending_action_items"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column(
            "attachments",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("messages", "attachments")
