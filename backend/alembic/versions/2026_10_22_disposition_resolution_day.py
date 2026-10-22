"""day-scoped dispositions with a structured move destination (#207)

The day loop learns two things about a resolution:

- ``resolution_day`` — the user-local day the outcome belongs to. Existing rows
  are backfilled from ``date(resolved_at)``, a UTC approximation that is good
  enough for history. New rows derive it from the request's day, or from the
  item's own local day *before* a move is applied, so a moved item is unresolved
  again on its destination day.
- ``destination`` — the structured place a ``moved`` item went (block start/end
  and recurrence scope, or a task's scheduled date/time/backlog flag). Nullable:
  the Android check-back path still records a move without rescheduling.

Revision ID: 2026_10_22_disposition_resolution_day
Revises: 2026_10_21_drop_coaching_commitments
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_22_disposition_resolution_day"
down_revision: str | Sequence[str] | None = "2026_10_21_drop_coaching_commitments"
branch_labels = None
depends_on = None

RESOLUTION_DAY_INDEX = "ix_coaching_dispositions_user_resolution_day"


def upgrade() -> None:
    # ``resolution_day`` is added nullable so the historical rows can be
    # backfilled before the column becomes required; ``batch_alter_table``
    # recreates the SQLite table with the final shape.
    with op.batch_alter_table("coaching_dispositions") as batch:
        batch.add_column(sa.Column("resolution_day", sa.Date(), nullable=True))
        batch.add_column(sa.Column("destination", sa.JSON(), nullable=True))
    op.execute(
        "UPDATE coaching_dispositions "
        "SET resolution_day = date(resolved_at) "
        "WHERE resolution_day IS NULL"
    )
    with op.batch_alter_table("coaching_dispositions") as batch:
        batch.alter_column("resolution_day", existing_type=sa.Date(), nullable=False)
    op.create_index(
        RESOLUTION_DAY_INDEX,
        "coaching_dispositions",
        ["user_id", "resolution_day"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(RESOLUTION_DAY_INDEX, table_name="coaching_dispositions")
    with op.batch_alter_table("coaching_dispositions") as batch:
        batch.drop_column("destination")
        batch.drop_column("resolution_day")
