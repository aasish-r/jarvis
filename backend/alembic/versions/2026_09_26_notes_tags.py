"""add tags to notes

Revision ID: 2026_09_26_notes_tags
Revises: 2026_09_26_notes_rename
Create Date: 2026-09-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_26_notes_tags"
down_revision: str | Sequence[str] | None = "2026_09_26_notes_rename"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("notes") as batch:
        batch.add_column(sa.Column("tags", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    with op.batch_alter_table("notes") as batch:
        batch.drop_column("tags")
