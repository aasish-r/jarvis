"""task sort_rank — manual ordering within priority bands

Revision ID: 2026_05_27_task_sort_rank
Revises: 2026_05_27_time_block_title
Create Date: 2026-05-27

Adds tasks.sort_rank (int) + composite index (user_id, priority, sort_rank).
Backfills per (user_id, priority) ordered by created_at ASC, with stride 1024.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_05_27_task_sort_rank"
down_revision: str | Sequence[str] | None = "2026_05_27_time_block_title"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STRIDE = 1024


def upgrade() -> None:
    op.add_column(
        "tasks",
        sa.Column("sort_rank", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index(
        "ix_tasks_user_priority_sort_rank",
        "tasks",
        ["user_id", "priority", "sort_rank"],
    )

    # Backfill: per (user_id, priority), assign STRIDE, 2*STRIDE, ... in created_at ASC order.
    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            "SELECT id FROM tasks ORDER BY user_id, priority, created_at, id"
        )
    ).fetchall()

    last_key: tuple[str, int] | None = None
    rank = 0
    for (task_id,) in rows:
        # Re-fetch the (user_id, priority) for this id — keeps the SQL portable.
        meta = conn.execute(
            sa.text("SELECT user_id, priority FROM tasks WHERE id = :id"),
            {"id": task_id},
        ).fetchone()
        key = (meta[0], meta[1])
        if key != last_key:
            rank = STRIDE
            last_key = key
        else:
            rank += STRIDE
        conn.execute(
            sa.text("UPDATE tasks SET sort_rank = :r WHERE id = :id"),
            {"r": rank, "id": task_id},
        )


def downgrade() -> None:
    op.drop_index("ix_tasks_user_priority_sort_rank", table_name="tasks")
    op.drop_column("tasks", "sort_rank")
