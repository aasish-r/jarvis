"""persist the weekly review draft and the behaviour contract

#188: the review is four steps and stops. One draft row per user and completed
week makes it resumable; the behaviour contract row stores the three things a
recurrence rule cannot (anchor, bad-day minimum, if–then). The behaviour itself
is an ordinary ``slot_series`` row, so this adds no second behaviour object.

Revision ID: 2026_10_20_weekly_review
Revises: 2026_10_20_timetable_exceptions
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_weekly_review"
down_revision: str | Sequence[str] | None = "2026_10_20_timetable_exceptions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "coach_weekly_reviews",
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("numbers", sa.JSON(), nullable=True),
        sa.Column("pattern", sa.JSON(), nullable=True),
        sa.Column("change_text", sa.Text(), nullable=True),
        sa.Column("behaviour", sa.JSON(), nullable=True),
        sa.Column("commitment_id", sa.String(length=36), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["commitment_id"], ["coaching_commitments.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "week_start", name="uq_coach_weekly_reviews_user_week"),
    )
    op.create_index(
        "ix_coach_weekly_reviews_user_week",
        "coach_weekly_reviews",
        ["user_id", "week_start"],
        unique=False,
    )

    op.create_table(
        "coach_behaviour_contracts",
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("behaviour", sa.Text(), nullable=False),
        sa.Column("anchor", sa.Text(), nullable=False),
        sa.Column("bad_day_minimum", sa.Text(), nullable=False),
        sa.Column("if_then", sa.Text(), nullable=False),
        sa.Column("series_id", sa.String(length=36), nullable=True),
        sa.Column("commitment_id", sa.String(length=36), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["series_id"], ["slot_series.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["commitment_id"], ["coaching_commitments.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "week_start",
            "behaviour",
            name="uq_coach_behaviour_contracts_user_week_behaviour",
        ),
    )
    op.create_index(
        "ix_coach_behaviour_contracts_user_week",
        "coach_behaviour_contracts",
        ["user_id", "week_start"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_coach_behaviour_contracts_user_week",
        table_name="coach_behaviour_contracts",
    )
    op.drop_table("coach_behaviour_contracts")
    op.drop_index("ix_coach_weekly_reviews_user_week", table_name="coach_weekly_reviews")
    op.drop_table("coach_weekly_reviews")
