"""persist the coach's daily digest

#186: the daily summary is where most observations belong. One row per batched
signal per local day, plus the payload the summary already renders. Unanswered
items carry over once (``carried_from`` marks the copy) and then expire, so the
table is the whole carry-over rule rather than a prompt convention.

Revision ID: 2026_10_20_digest_items
Revises: 2026_10_20_day_dispositions
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_digest_items"
down_revision: str | Sequence[str] | None = "2026_10_20_day_dispositions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "coaching_digest_items",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("ref_type", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("ref_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("carried_from", sa.Date(), nullable=True),
        sa.Column("answer_reason", sa.String(length=32), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "day",
            "kind",
            "ref_type",
            "ref_id",
            name="uq_coaching_digest_items_user_day_signal",
        ),
    )
    op.create_index(
        "ix_coaching_digest_items_user_day_status",
        "coaching_digest_items",
        ["user_id", "day", "status"],
        unique=False,
    )
    op.add_column(
        "daily_reflections",
        sa.Column("digest_items", sa.JSON(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("daily_reflections", "digest_items")
    op.drop_index(
        "ix_coaching_digest_items_user_day_status",
        table_name="coaching_digest_items",
    )
    op.drop_table("coaching_digest_items")
