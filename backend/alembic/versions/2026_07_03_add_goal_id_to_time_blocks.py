"""add goal_id to time_blocks

Revision ID: add_goal_id_to_time_blocks_20260703
Revises: reflect_learnings_20260701
Create Date: 2026-07-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "add_goal_id_to_time_blocks_20260703"
down_revision: str | Sequence[str] | None = "reflect_learnings_20260701"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("time_blocks") as batch_op:
        batch_op.add_column(
            sa.Column("goal_id", sa.String(length=36), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_time_blocks_goal_id_goals",
            "goals",
            ["goal_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            "ix_time_blocks_goal_id", ["goal_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("time_blocks") as batch_op:
        batch_op.drop_index("ix_time_blocks_goal_id")
        batch_op.drop_constraint("fk_time_blocks_goal_id_goals", type_="foreignkey")
        batch_op.drop_column("goal_id")
