"""add the memory pause switch to user_settings (#290, T2)

``memory_enabled`` is the "Let Jarvis remember things" toggle: default on,
additive, and it only gates *new* saves. Existing facts stay visible and are
still injected into the Assistant's context, so pausing never deletes data.
Backfilled to true for existing rows by the server default.

Revision ID: 2026_10_27_memory_enabled
Revises: 2026_10_27_memories
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_27_memory_enabled"
down_revision: str | Sequence[str] | None = "2026_10_27_memories"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("user_settings") as batch:
        batch.add_column(
            sa.Column(
                "memory_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("1"),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("user_settings") as batch:
        batch.drop_column("memory_enabled")
