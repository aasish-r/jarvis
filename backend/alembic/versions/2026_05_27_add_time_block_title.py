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


def _has_time_block_title_column() -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(column["name"] == "title" for column in inspector.get_columns("time_blocks"))


def upgrade() -> None:
    bind = op.get_bind()
    if not _has_time_block_title_column():
        op.add_column(
            "time_blocks",
            sa.Column("title", sa.String(length=255), nullable=False, server_default="Time Block"),
        )

    # SQLite cannot drop a column default with a direct ALTER COLUMN statement.
    if bind.dialect.name != "sqlite":
        op.alter_column(
            "time_blocks",
            "title",
            existing_type=sa.String(length=255),
            existing_nullable=False,
            server_default=None,
        )


def downgrade() -> None:
    if _has_time_block_title_column():
        op.drop_column("time_blocks", "title")
