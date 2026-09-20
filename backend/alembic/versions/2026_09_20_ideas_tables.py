"""add ideas tables

Revision ID: 2026_09_20_ideas_tables
Revises: 2026_09_16_slot_series
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_20_ideas_tables"
down_revision: str | Sequence[str] | None = "2026_09_16_slot_series"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "idea_lists",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_idea_lists_user_id", "idea_lists", ["user_id"])

    op.create_table(
        "ideas",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("list_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("url", sa.String(length=1000), nullable=True),
        sa.Column("is_favourite", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["list_id"], ["idea_lists.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ideas_user_id", "ideas", ["user_id"])
    op.create_index("ix_ideas_list_id", "ideas", ["list_id"])

    op.create_table(
        "idea_list_tasks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("list_id", sa.String(length=36), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["list_id"], ["idea_lists.id"]),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("list_id", "task_id"),
    )
    op.create_index("ix_idea_list_tasks_list_id", "idea_list_tasks", ["list_id"])
    op.create_index("ix_idea_list_tasks_task_id", "idea_list_tasks", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_idea_list_tasks_task_id", table_name="idea_list_tasks")
    op.drop_index("ix_idea_list_tasks_list_id", table_name="idea_list_tasks")
    op.drop_table("idea_list_tasks")
    op.drop_index("ix_ideas_list_id", table_name="ideas")
    op.drop_index("ix_ideas_user_id", table_name="ideas")
    op.drop_table("ideas")
    op.drop_index("ix_idea_lists_user_id", table_name="idea_lists")
    op.drop_table("idea_lists")
