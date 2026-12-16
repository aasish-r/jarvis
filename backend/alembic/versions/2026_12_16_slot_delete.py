"""a planner slot can be deleted, not only cancelled (ADR-0064)

``time_blocks.status`` gains ``deleted``: the slot should never have existed.
The row stays as a tombstone so Undo can bring it back and so a deleted series
occurrence is never re-materialized (``uq_time_blocks_series_start`` and the
materializer's existing-start check still see it). ``status_before_delete``
holds the status Undo puts back; it is set only while the row is deleted.

The batch rebuild of ``time_blocks`` keeps its partial unique indexes
(``uq_time_blocks_user_in_progress``, ``uq_time_blocks_series_start``); the
migration test pins that.

Downgrade removes deleted rows for good (with their task links and feedback,
which SQLite does not cascade, and unlinks any focus pause that pointed at one)
before the constraint tightens again: an older
build has no way to hide them, and showing a slot the owner deleted would be
worse than losing the Undo.

Revision ID: 2026_12_16_slot_delete
Revises: 2026_12_14_finance_candidate_stated_time
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_12_16_slot_delete"
down_revision: str | Sequence[str] | None = "2026_12_14_finance_candidate_stated_time"
branch_labels = None
depends_on = None

BLOCK_STATUS_CONSTRAINT = "ck_time_blocks_status"


def upgrade() -> None:
    with op.batch_alter_table("time_blocks") as batch:
        batch.add_column(sa.Column("status_before_delete", sa.String(length=50), nullable=True))
        batch.drop_constraint(BLOCK_STATUS_CONSTRAINT, type_="check")
        batch.create_check_constraint(
            BLOCK_STATUS_CONSTRAINT,
            "status IN ('planned', 'in_progress', 'done', 'cancelled', 'deleted')",
        )


def downgrade() -> None:
    deleted = "SELECT id FROM time_blocks WHERE status = 'deleted'"
    op.execute(f"DELETE FROM time_block_tasks WHERE time_block_id IN ({deleted})")
    op.execute(f"DELETE FROM session_feedback WHERE time_block_id IN ({deleted})")
    op.execute(
        f"UPDATE mental_focus_pauses SET time_block_id = NULL WHERE time_block_id IN ({deleted})"
    )
    op.execute("DELETE FROM time_blocks WHERE status = 'deleted'")
    with op.batch_alter_table("time_blocks") as batch:
        batch.drop_constraint(BLOCK_STATUS_CONSTRAINT, type_="check")
        batch.create_check_constraint(
            BLOCK_STATUS_CONSTRAINT,
            "status IN ('planned', 'in_progress', 'done', 'cancelled')",
        )
        batch.drop_column("status_before_delete")
