"""add persisted planner focus sessions

Revision ID: 2026_09_05_planner_focus_sessions
Revises: 2026_09_04_health_connect_imports
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_05_planner_focus_sessions"
down_revision: str | Sequence[str] | None = "2026_09_04_health_connect_imports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("time_blocks") as batch:
        batch.alter_column("ends_at", existing_type=sa.DateTime(), nullable=True)
    op.create_index(
        "uq_time_blocks_user_in_progress",
        "time_blocks",
        ["user_id"],
        unique=True,
        sqlite_where=sa.text("status = 'in_progress'"),
        postgresql_where=sa.text("status = 'in_progress'"),
    )


def downgrade() -> None:
    op.drop_index("uq_time_blocks_user_in_progress", table_name="time_blocks")
    with op.batch_alter_table("time_blocks") as batch:
        batch.alter_column("ends_at", existing_type=sa.DateTime(), nullable=False)
