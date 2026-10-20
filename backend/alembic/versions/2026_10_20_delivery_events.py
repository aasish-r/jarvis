"""record coaching delivery events

#183: check-back delivery is computed and must be auditable. One additive table
stores the lifecycle of a raised signal — ``sent`` when a check-back is staged,
``opened`` when the user opens it, ``answered`` when the promise resolves,
``changed`` when the resolution moves or drops it, and ``ignored`` when the bell
item is dismissed. The rows are evidence, never a score: they let the soak
measure whether the loop is usable and whether ignoring twice really silences
the coach.

Revision ID: 2026_10_20_delivery_events
Revises: 2026_10_20_routine_windows
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_delivery_events"
down_revision: str | Sequence[str] | None = "2026_10_20_routine_windows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "coaching_delivery_events",
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("ref_type", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("ref_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("event", sa.String(length=16), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_coaching_delivery_events_user_kind_created",
        "coaching_delivery_events",
        ["user_id", "kind", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_coaching_delivery_events_user_kind_created",
        table_name="coaching_delivery_events",
    )
    op.drop_table("coaching_delivery_events")
