"""allow active planner focus sessions

Revision ID: 2026_09_06_allow_in_progress_time_block_status
Revises: 2026_09_05_planner_focus_sessions
"""

from collections.abc import Sequence

from alembic import op

revision: str = "2026_09_06_allow_in_progress_time_block_status"
down_revision: str | Sequence[str] | None = "2026_09_05_planner_focus_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("time_blocks") as batch:
        batch.drop_constraint("ck_time_blocks_status", type_="check")
        batch.create_check_constraint(
            "ck_time_blocks_status",
            "status IN ('planned', 'in_progress', 'done', 'missed', 'cancelled')",
        )


def downgrade() -> None:
    with op.batch_alter_table("time_blocks") as batch:
        batch.drop_constraint("ck_time_blocks_status", type_="check")
        batch.create_check_constraint(
            "ck_time_blocks_status",
            "status IN ('planned', 'done', 'missed', 'cancelled')",
        )
