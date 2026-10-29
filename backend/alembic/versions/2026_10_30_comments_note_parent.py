"""let a comment attach to a task OR a note

Generalizes the single ``task_comments`` table so one comment has exactly one
parent: a task (all existing rows, behavior unchanged) or a note. ``task_id``
becomes nullable, ``note_id`` is added with an ``ON DELETE CASCADE`` FK to
``notes``, and a CHECK constraint enforces exactly one parent.

Revision ID: 2026_10_30_comments_note_parent
Revises: 2026_10_28_task_quota_count
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_30_comments_note_parent"
down_revision: str | Sequence[str] | None = "2026_10_28_task_quota_count"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PARENT_CHECK = (
    "(task_id IS NOT NULL AND note_id IS NULL) OR (task_id IS NULL AND note_id IS NOT NULL)"
)


def upgrade() -> None:
    with op.batch_alter_table("task_comments") as batch_op:
        batch_op.add_column(sa.Column("note_id", sa.String(length=36), nullable=True))
        batch_op.alter_column("task_id", existing_type=sa.String(length=36), nullable=True)
        batch_op.create_foreign_key(
            "fk_task_comments_note_id_notes",
            "notes",
            ["note_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_index("ix_task_comments_note_id", ["note_id"])
        batch_op.create_check_constraint("ck_task_comments_exactly_one_parent", _PARENT_CHECK)


def downgrade() -> None:
    # A note comment cannot survive dropping ``note_id`` (its ``task_id`` is
    # NULL), so the revert deletes those comments and their attachment rows
    # instead of leaving rows that cannot satisfy the restored NOT NULL.
    op.execute(
        "DELETE FROM comment_attachments WHERE comment_id IN "
        "(SELECT id FROM task_comments WHERE note_id IS NOT NULL)"
    )
    op.execute("DELETE FROM task_comments WHERE note_id IS NOT NULL")
    with op.batch_alter_table("task_comments") as batch_op:
        batch_op.drop_constraint("ck_task_comments_exactly_one_parent", type_="check")
        batch_op.drop_index("ix_task_comments_note_id")
        batch_op.drop_constraint("fk_task_comments_note_id_notes", type_="foreignkey")
        batch_op.drop_column("note_id")
        batch_op.alter_column("task_id", existing_type=sa.String(length=36), nullable=False)
