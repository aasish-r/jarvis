"""Keep answered pending actions with their resolution (#549 review)

``pending_actions.resolution`` is ``approved`` or ``rejected`` once the owner
answers a staged destructive action; ``NULL`` while it is open (or expired).
Approve/reject used to delete the row, so a journal note that staged it could
only guess how it ended. The row now stays, answered.

Downgrade deletes answered rows first: the old code treats any unexpired row as
open, so keeping them would let an approved action be approved again.

Revision ID: 2026_11_28_pending_action_resolution
Revises: 2026_11_28_journal_notes_and_threads
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_28_pending_action_resolution"
down_revision: str | Sequence[str] | None = "2026_11_28_journal_notes_and_threads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("pending_actions") as batch:
        batch.add_column(sa.Column("resolution", sa.String(16), nullable=True))


def downgrade() -> None:
    op.execute("DELETE FROM pending_actions WHERE resolution IS NOT NULL")
    with op.batch_alter_table("pending_actions") as batch:
        batch.drop_column("resolution")
