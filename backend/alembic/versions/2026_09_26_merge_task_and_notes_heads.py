"""merge task and notes heads

Revision ID: 2026_09_26_merge_task_and_notes_heads
Revises: 2026_09_26_drop_allow_destructive_actions, 2026_09_26_notes_tags
"""

from collections.abc import Sequence

revision: str = "2026_09_26_merge_task_and_notes_heads"
down_revision: str | Sequence[str] | None = (
    "2026_09_26_drop_allow_destructive_actions",
    "2026_09_26_notes_tags",
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
