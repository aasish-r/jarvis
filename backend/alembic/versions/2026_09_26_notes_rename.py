"""rename ideas tables to notes

Revision ID: 2026_09_26_notes_rename
Revises: 2026_09_25_task_deleted_at
"""

from collections.abc import Sequence

from alembic import op

revision: str = "2026_09_26_notes_rename"
down_revision: str | Sequence[str] | None = "2026_09_25_task_deleted_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.rename_table("idea_lists", "note_lists")
    op.rename_table("ideas", "notes")
    op.rename_table("idea_list_tasks", "note_list_tasks")
    with op.batch_alter_table("notes") as batch:
        batch.alter_column("note", new_column_name="body")


def downgrade() -> None:
    with op.batch_alter_table("notes") as batch:
        batch.alter_column("body", new_column_name="note")
    op.rename_table("note_list_tasks", "idea_list_tasks")
    op.rename_table("notes", "ideas")
    op.rename_table("note_lists", "idea_lists")
