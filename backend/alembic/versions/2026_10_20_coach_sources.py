"""add coach_sources consent map to user_settings

#171: one visible "what the coach may read" surface with four signal families.
Additive only — one non-null JSON column backfilled with conservative defaults
(journal and calendar/timetable on; activity/health and cycle off). Switching a
family off stops new reads and signals; stored data is kept and never deleted.

Revision ID: 2026_10_20_coach_sources
Revises: 2026_10_20_gcal_busy_cache
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import sqlite

revision: str = "2026_10_20_coach_sources"
down_revision: str | Sequence[str] | None = "2026_10_20_gcal_busy_cache"
branch_labels = None
depends_on = None

DEFAULT_COACH_SOURCES = (
    '{"journal": true, "calendar_timetable": true, "activity_health": false, "cycle": false}'
)


def upgrade() -> None:
    op.add_column(
        "user_settings",
        sa.Column(
            "coach_sources",
            sqlite.JSON(),
            nullable=False,
            server_default=sa.text(f"'{DEFAULT_COACH_SOURCES}'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("user_settings", "coach_sources")
