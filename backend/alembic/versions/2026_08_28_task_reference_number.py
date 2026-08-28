"""add per-user task reference numbers

Revision ID: 2026_08_28_task_reference_number
Revises: 2026_08_24_notification_dismissal
Create Date: 2026-08-28
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_08_28_task_reference_number"
down_revision: str | Sequence[str] | None = "2026_08_24_notification_dismissal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("reference_number", sa.Integer(), nullable=True))

    conn = op.get_bind()
    rows = conn.execute(
        sa.text("SELECT id, user_id FROM tasks ORDER BY user_id, created_at, id")
    ).fetchall()
    references: dict[str, int] = {}
    for task_id, user_id in rows:
        reference = references.get(user_id, 999) + 1
        references[user_id] = reference
        conn.execute(
            sa.text("UPDATE tasks SET reference_number = :reference WHERE id = :id"),
            {"reference": reference, "id": task_id},
        )

    with op.batch_alter_table("tasks") as batch_op:
        batch_op.alter_column("reference_number", nullable=False)
        batch_op.create_unique_constraint(
            "uq_tasks_user_reference_number", ["user_id", "reference_number"]
        )


def downgrade() -> None:
    with op.batch_alter_table("tasks") as batch_op:
        batch_op.drop_constraint("uq_tasks_user_reference_number", type_="unique")
        batch_op.drop_column("reference_number")
