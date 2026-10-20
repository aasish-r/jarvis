"""persist the declared weekly timetable

#195: one additive table for the user's recurring weekly structure — the
declared layer of the timetable ("deep work 10–12 and 14–16 every weekday",
"sleep 22:30–06:45"). A row carries a kind (sleep/work/focus/life/play), a
source (declared, or inferred for the #194-seeded first draft), a Mon-first
``MTWTFSS`` weekday mask, a local wall-clock start time and a duration.

No instants are stored: the concrete intervals are derived per local day at read
time, so DST and travel are handled by the clock seam rather than by stored
offsets. The unique key is the identity guard for the correction pass; the
index backs the declared-only free-block read.

Revision ID: 2026_10_20_routine_windows
Revises: 2026_10_20_coaching_commitments
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_routine_windows"
down_revision: str | Sequence[str] | None = "2026_10_20_coaching_commitments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "routine_windows",
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False, server_default="declared"),
        sa.Column("weekdays", sa.String(length=7), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('sleep', 'work', 'focus', 'life', 'play')",
            name="ck_routine_windows_kind",
        ),
        sa.CheckConstraint(
            "source IN ('declared', 'inferred')",
            name="ck_routine_windows_source",
        ),
        sa.CheckConstraint(
            "duration_minutes >= 1 AND duration_minutes <= 1440",
            name="ck_routine_windows_duration",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "kind",
            "weekdays",
            "start_time",
            name="uq_routine_windows_user_identity",
        ),
    )
    op.create_index(
        "ix_routine_windows_user_kind_source",
        "routine_windows",
        ["user_id", "kind", "source"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_routine_windows_user_kind_source", table_name="routine_windows")
    op.drop_table("routine_windows")
