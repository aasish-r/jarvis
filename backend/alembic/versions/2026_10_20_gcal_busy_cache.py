"""cache the calendar busy/free rollup

#169: persist per-user-local-day busy intervals so the coach can answer "when
is the user busy / free" without a live ``events.list`` per question, while a
disconnected, stale or never-synced calendar reads as unknown rather than free.
Additive only:

- two nullable cache-state columns on the existing ``gcal_connections``
  (``cache_synced_at`` = last successful full-window sync,
  ``cache_sync_error`` = last failure reason); and
- two new tables:
  - ``gcal_busy_days`` — the daily rollup header, one row per user-local day.
    Row existence is the "this day was synced" marker (an empty day still has a
    row with ``busy_seconds = 0``), and ``timezone`` records the zone that
    defined the bucket.
  - ``gcal_busy_intervals`` — busy intervals clipped to one local day, with the
    ``(source_calendar_id, source_event_id)`` source identity. No titles or
    descriptions are stored.

The unique constraints are the per-day replacement/idempotency guards;
``local_date`` indexes back the retention purge.

Revision ID: 2026_10_20_gcal_busy_cache
Revises: 2026_10_03_drop_telegram_tables
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_gcal_busy_cache"
down_revision: str | Sequence[str] | None = "2026_10_03_drop_telegram_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("gcal_connections", sa.Column("cache_synced_at", sa.DateTime(), nullable=True))
    op.add_column("gcal_connections", sa.Column("cache_sync_error", sa.String(length=255), nullable=True))

    op.create_table(
        "gcal_busy_days",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("busy_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("event_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "synced_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "local_date", name="uq_gcal_busy_days_user_date"),
    )
    op.create_index("ix_gcal_busy_days_local_date", "gcal_busy_days", ["local_date"], unique=False)

    op.create_table(
        "gcal_busy_intervals",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("starts_at", sa.DateTime(), nullable=False),
        sa.Column("ends_at", sa.DateTime(), nullable=False),
        sa.Column("all_day", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("source_calendar_id", sa.String(length=255), nullable=False),
        sa.Column("source_event_id", sa.String(length=1024), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "local_date",
            "source_calendar_id",
            "source_event_id",
            name="uq_gcal_busy_intervals_identity",
        ),
    )
    op.create_index(
        "ix_gcal_busy_intervals_user_date",
        "gcal_busy_intervals",
        ["user_id", "local_date"],
        unique=False,
    )
    op.create_index(
        "ix_gcal_busy_intervals_local_date",
        "gcal_busy_intervals",
        ["local_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_gcal_busy_intervals_local_date", table_name="gcal_busy_intervals")
    op.drop_index("ix_gcal_busy_intervals_user_date", table_name="gcal_busy_intervals")
    op.drop_table("gcal_busy_intervals")
    op.drop_index("ix_gcal_busy_days_local_date", table_name="gcal_busy_days")
    op.drop_table("gcal_busy_days")
    op.drop_column("gcal_connections", "cache_sync_error")
    op.drop_column("gcal_connections", "cache_synced_at")
