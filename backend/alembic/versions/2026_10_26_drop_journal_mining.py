"""drop the journal mining markers and decline the pending mined candidates

The deterministic journal intention miner is deleted, so the pair it wrote with
goes too:

- ``journal_mine_markers`` only existed to let a mining pass skip a journal
  entry whose content hash had not changed; nothing reads it any more.
- ``coaching_candidate`` is no longer a suggestion type. Any still-pending rows
  are marked dismissed with a resolution timestamp, so the inbox stops offering
  a candidate the product can no longer produce or act on.

Downgrade restores the empty marker table. The dismissal is deliberately not
reversible: pending candidates became indistinguishable from the ones the user
had already dismissed.

Revision ID: 2026_10_26_drop_journal_mining
Revises: 2026_10_25_task_series
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_26_drop_journal_mining"
down_revision: str | Sequence[str] | None = "2026_10_25_task_series"
branch_labels = None
depends_on = None

MARKERS_USER_INDEX = "ix_journal_mine_markers_user"
MARKERS_USER_SOURCE_UNIQUE = "uq_journal_mine_markers_user_source"


def _create_markers_table() -> None:
    """The pre-deletion shape, exactly as 2026_10_20_journal_mining created it."""
    op.create_table(
        "journal_mine_markers",
        sa.Column("input_source_id", sa.String(length=36), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("mined_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["input_source_id"], ["input_sources.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "input_source_id", name=MARKERS_USER_SOURCE_UNIQUE
        ),
    )
    op.create_index(MARKERS_USER_INDEX, "journal_mine_markers", ["user_id"], unique=False)


def upgrade() -> None:
    # Rows first: the type disappears with the miner, so a pending candidate has
    # nowhere left to go.
    op.execute(
        "UPDATE suggestions SET status = 'dismissed', resolved_at = CURRENT_TIMESTAMP "
        "WHERE type = 'coaching_candidate' AND status = 'pending'"
    )

    op.drop_index(MARKERS_USER_INDEX, table_name="journal_mine_markers")
    op.drop_table("journal_mine_markers")


def downgrade() -> None:
    """Recreate the empty marker structure; the dismissed candidates stay dismissed."""
    _create_markers_table()
