"""A settled journal note remembers the line that settled it (#549 T10)

``journal_notes.settled_line`` is the owner-written line whose writing settled
a ``needs_ok`` note. The reader lists it beside the note's ``source_line`` so
an edit to either line corrects the note's action. Nullable: existing and
unsettled notes have none.

Revision ID: 2026_11_28_journal_note_settled_line
Revises: 2026_11_28_pending_action_resolution
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_28_journal_note_settled_line"
down_revision: str | Sequence[str] | None = "2026_11_28_pending_action_resolution"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("journal_notes") as batch:
        batch.add_column(sa.Column("settled_line", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("journal_notes") as batch:
        batch.drop_column("settled_line")
