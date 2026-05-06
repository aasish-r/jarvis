"""add why to goals

Revision ID: 4db693880a36
Revises: ed28ebf3ae35
Create Date: 2026-05-06 15:14:15.593632

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4db693880a36"
down_revision: str | Sequence[str] | None = "ed28ebf3ae35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "goals",
        sa.Column("why", sa.Text(), nullable=False, server_default=""),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("goals", "why")
