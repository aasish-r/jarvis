"""add notification dismissal state

Revision ID: 2026_08_24_notification_dismissal
Revises: 2026_08_02_cycle_health_context
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_08_24_notification_dismissal"
down_revision: str | Sequence[str] | None = "2026_08_02_cycle_health_context"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("notifications", sa.Column("dismissed_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("notifications", "dismissed_at")
