"""add title to time blocks

Revision ID: 2026_05_27_time_block_title
Revises: 2026_05_27_merge_heads
Create Date: 2026-05-27

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_05_27_time_block_title"
down_revision: str | None = "2026_05_27_merge_heads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "time_blocks",
        sa.Column("title", sa.String(length=255), nullable=False, server_default="Time Block"),
    )
    op.alter_column("time_blocks", "title", server_default=None)


def downgrade() -> None:
    op.drop_column("time_blocks", "title")
