"""delete comments and attachments whose note no longer exists (#578)

Deleting a note left its comments behind because SQLite does not enforce
``ON DELETE CASCADE``. The service now deletes them; this removes the ones
already orphaned. The downgrade is a no-op (deleted rows cannot come back).

Revision ID: 2026_12_13_orphan_note_comments
Revises: 2026_12_13_drop_goal_progress_sentiment
"""

from collections.abc import Sequence

from alembic import op

revision: str = "2026_12_13_orphan_note_comments"
down_revision: str | Sequence[str] | None = "2026_12_13_drop_goal_progress_sentiment"
branch_labels = None
depends_on = None

_ORPHANS = "SELECT id FROM task_comments WHERE note_id IS NOT NULL AND note_id NOT IN (SELECT id FROM notes)"


def upgrade() -> None:
    op.execute(f"DELETE FROM comment_attachments WHERE comment_id IN ({_ORPHANS})")
    op.execute(f"DELETE FROM task_comments WHERE id IN ({_ORPHANS})")


def downgrade() -> None:
    pass
