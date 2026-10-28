"""collapse slot types to focus | meeting

The planner keeps two kinds of slot: a focus block (anything the day asks of
you) and a meeting (a fixed-time block that is not work you keep or drop).
``task``, ``break`` and ``personal`` are gone from the API contract, so the
stored rows are backfilled:

- ``task`` → ``focus``: a scheduled task was already a focus-style day item
  (check-in, day-loop item, focus trend, reality overlay), and the board →
  Planner handoff now writes focus blocks for its tasks.
- ``personal``/``break`` → ``meeting``: both were "shape of the day" blocks —
  no end-of-slot check-in, not a coaching day item and not in focus trends —
  which is exactly how a meeting block behaves.

Downgrade cannot restore the lost distinctions (a focus row may have been a
task row, and a meeting row may have been personal or break), so it is a no-op;
the two surviving values are valid under the old contract.

Revision ID: 2026_10_28_slot_types
Revises: 2026_10_27_memory_enabled
"""

from collections.abc import Sequence

from alembic import op

revision: str = "2026_10_28_slot_types"
down_revision: str | Sequence[str] | None = "2026_10_27_memory_enabled"
branch_labels = None
depends_on = None

#: Tables that carry a slot's block_type (a series and its materialized blocks).
SLOT_TYPE_TABLES = ("time_blocks", "slot_series")


def upgrade() -> None:
    for table in SLOT_TYPE_TABLES:
        op.execute(
            f"UPDATE {table} SET block_type = 'meeting' "
            "WHERE block_type IN ('personal', 'break')"
        )
        op.execute(
            f"UPDATE {table} SET block_type = 'focus' WHERE block_type = 'task'"
        )


def downgrade() -> None:
    """The removed distinctions are not recoverable; the rows stay focus/meeting."""
