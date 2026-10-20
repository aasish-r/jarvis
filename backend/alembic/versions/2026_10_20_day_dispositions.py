"""record one disposition per unfinished item

#182: the day loop closes honestly. A disposition is a fact about one
resolution, not a column on the work item, so the same block or task can be
resolved twice with different reasons over time. ``ref_type`` names the owning
object (``time_block | task | commitment``), ``reason`` is the closed eight-value
vocabulary, and ``resolved_at`` is when the user closed it.

Revision ID: 2026_10_20_day_dispositions
Revises: 2026_10_20_delivery_events
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_day_dispositions"
down_revision: str | Sequence[str] | None = "2026_10_20_delivery_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "coaching_dispositions",
        sa.Column("ref_type", sa.String(length=20), nullable=False),
        sa.Column("ref_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "ref_type IN ('time_block', 'task', 'commitment')",
            name="ck_coaching_dispositions_ref_type",
        ),
        sa.CheckConstraint(
            "status IN ('done', 'moved', 'dropped')",
            name="ck_coaching_dispositions_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "ref_type", "ref_id", name="uq_coaching_dispositions_user_ref"
        ),
    )
    op.create_index(
        "ix_coaching_dispositions_user_resolved",
        "coaching_dispositions",
        ["user_id", "resolved_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_coaching_dispositions_user_resolved",
        table_name="coaching_dispositions",
    )
    op.drop_table("coaching_dispositions")
