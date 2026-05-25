"""add time_blocks and time_block_tasks tables

Revision ID: time_blocks_2605
Revises: fec92e3d3d66
Create Date: 2026-05-25

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "time_blocks_2605"
down_revision: str | None = "fec92e3d3d66"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "time_blocks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("block_type", sa.String(50), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("starts_at", sa.DateTime, nullable=False),
        sa.Column("ends_at", sa.DateTime, nullable=False),
        sa.Column("status", sa.String(50), nullable=False, server_default="planned"),
        sa.Column("effort_category", sa.String(50), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_table(
        "time_block_tasks",
        sa.Column(
            "time_block_id",
            sa.String(36),
            sa.ForeignKey("time_blocks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "task_id",
            sa.String(36),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index("ix_time_blocks_user_starts", "time_blocks", ["user_id", "starts_at"])
    op.create_index("ix_time_block_tasks_task_id", "time_block_tasks", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_time_block_tasks_task_id", table_name="time_block_tasks")
    op.drop_index("ix_time_blocks_user_starts", table_name="time_blocks")
    op.drop_table("time_block_tasks")
    op.drop_table("time_blocks")
