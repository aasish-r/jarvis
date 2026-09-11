"""add view_references to messages

Revision ID: 2026_09_12_message_view_references
Revises: 2026_09_11_conversation_shell
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_12_message_view_references"
down_revision: str | Sequence[str] | None = "2026_09_11_conversation_shell"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column(
            "view_references",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("messages", "view_references")
