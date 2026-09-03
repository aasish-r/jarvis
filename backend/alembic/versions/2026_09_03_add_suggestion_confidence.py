"""add confidence to suggestions

Revision ID: 2026_09_03_add_suggestion_confidence
Revises: 2026_09_02_period_access_grants
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_03_add_suggestion_confidence"
down_revision: str | Sequence[str] | None = "2026_09_02_period_access_grants"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("suggestions", sa.Column("confidence", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("suggestions", "confidence")
