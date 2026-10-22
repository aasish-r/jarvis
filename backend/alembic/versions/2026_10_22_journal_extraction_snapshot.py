"""journal extraction snapshot and one row per user/type/date (#212)

Groundwork for instant extraction: an entry remembers the text that was
actually extracted, so "stale" becomes a snapshot comparison instead of "a
write happened after extraction".

- ``extracted_content`` — nullable snapshot of ``content`` at the moment a run
  succeeded. Existing rows stay ``NULL``, which means "never extracted" and
  leaves their status alone.
- ``uq_input_sources_user_type_date`` — a partial unique index over
  ``(user_id, type, date)`` scoped to journal rows (``type = 'journal'``), so a
  lost race between two writers can no longer create a second journal entry for
  the same day. Other input-source types (fitness capture, generic inputs) may
  still hold several rows per day and are unaffected.

Revision ID: 2026_10_22_journal_extraction_snapshot
Revises: 2026_10_22_disposition_resolution_day
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_22_journal_extraction_snapshot"
down_revision: str | Sequence[str] | None = "2026_10_22_disposition_resolution_day"
branch_labels = None
depends_on = None

UNIQUE_INDEX = "uq_input_sources_user_type_date"


def upgrade() -> None:
    with op.batch_alter_table("input_sources") as batch:
        batch.add_column(sa.Column("extracted_content", sa.Text(), nullable=True))
    op.create_index(
        UNIQUE_INDEX,
        "input_sources",
        ["user_id", "type", "date"],
        unique=True,
        sqlite_where=sa.text("type = 'journal'"),
    )


def downgrade() -> None:
    op.drop_index(UNIQUE_INDEX, table_name="input_sources")
    with op.batch_alter_table("input_sources") as batch:
        batch.drop_column("extracted_content")
