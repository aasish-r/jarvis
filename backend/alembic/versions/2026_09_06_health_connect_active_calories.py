"""store Health Connect daily active calories

Revision ID: 2026_09_06_health_connect_active_calories
Revises: 2026_09_06_allow_in_progress_time_block_status
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_06_health_connect_active_calories"
down_revision: str | Sequence[str] | None = "2026_09_06_allow_in_progress_time_block_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "health_connect_daily_activity",
        sa.Column("active_calories_burned", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("health_connect_daily_activity", "active_calories_burned")
