"""add life_area to goals, tasks, and time blocks plus goal parent link

Revision ID: add_life_area_and_goal_parent_20260701
Revises: mental_focus_habits
Create Date: 2026-07-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "add_life_area_and_goal_parent_20260701"
down_revision: str | Sequence[str] | None = "mental_focus_habits"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("goals") as batch_op:
        batch_op.add_column(
            sa.Column("parent_goal_id", sa.String(length=36), nullable=True)
        )
        batch_op.add_column(
            sa.Column("life_area", sa.String(length=20), nullable=False, server_default="personal")
        )
        batch_op.create_foreign_key(
            "fk_goals_parent_goal_id_goals",
            "goals",
            ["parent_goal_id"],
            ["id"],
        )

    op.add_column(
        "tasks",
        sa.Column("life_area", sa.String(length=20), nullable=False, server_default="personal"),
    )
    op.add_column(
        "time_blocks",
        sa.Column("life_area", sa.String(length=20), nullable=False, server_default="personal"),
    )

    op.execute(sa.text("UPDATE goals SET life_area = 'personal' WHERE life_area IS NULL"))
    op.execute(sa.text("UPDATE tasks SET life_area = 'personal' WHERE life_area IS NULL"))
    op.execute(sa.text("UPDATE time_blocks SET life_area = 'personal' WHERE life_area IS NULL"))


def downgrade() -> None:
    op.drop_column("time_blocks", "life_area")
    op.drop_column("tasks", "life_area")

    with op.batch_alter_table("goals") as batch_op:
        batch_op.drop_constraint("fk_goals_parent_goal_id_goals", type_="foreignkey")
        batch_op.drop_column("life_area")
        batch_op.drop_column("parent_goal_id")
