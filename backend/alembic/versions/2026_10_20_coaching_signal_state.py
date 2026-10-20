"""add coaching signal state for the signal framework

#173: one row per `(user_id, kind, ref_type, ref_id)` holding the repetition
state — last raised, raised count, last outcome and any suppression — so the
coach raises one signal per turn and stays quiet through cooldowns. Additive
only; the framework is not wired to a surface in this issue, so there is no
backfill and no data migration.

`ref_type`/`ref_id` are non-null with an empty-string sentinel (no default in
the schema) so the unique constraint behaves the same on SQLite and Postgres,
where NULLs would be distinct.

Revision ID: 2026_10_20_coaching_signal_state
Revises: 2026_10_20_coach_sources
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_coaching_signal_state"
down_revision: str | Sequence[str] | None = "2026_10_20_coach_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "coaching_signal_state",
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("ref_type", sa.String(length=32), nullable=False),
        sa.Column("ref_id", sa.String(length=64), nullable=False),
        sa.Column("last_raised_at", sa.DateTime(), nullable=True),
        sa.Column("raised_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_outcome", sa.String(length=32), nullable=True),
        sa.Column("suppressed_until", sa.DateTime(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "kind",
            "ref_type",
            "ref_id",
            name="uq_coaching_signal_state_user_signal",
        ),
    )
    op.create_index(
        "ix_coaching_signal_state_user", "coaching_signal_state", ["user_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_coaching_signal_state_user", table_name="coaching_signal_state")
    op.drop_table("coaching_signal_state")
