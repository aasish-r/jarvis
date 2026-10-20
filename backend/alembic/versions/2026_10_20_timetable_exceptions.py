"""typed timetable exceptions that change the free-block arithmetic

#196: a holiday, travel, illness or other exception means the declared weekly
structure does not apply, so the declared windows are removed for the affected
dates (the calendar still counts as busy). The type is stored, not just the
note, because it changes how the day is read and offered.

Overlapping ranges are refused at the service boundary; the inclusive range and
a 60-day cap keep the arithmetic bounded.

Revision ID: 2026_10_20_timetable_exceptions
Revises: 2026_10_20_journal_mining
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_timetable_exceptions"
down_revision: str | Sequence[str] | None = "2026_10_20_journal_mining"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "timetable_exceptions",
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('holiday', 'travel', 'sick', 'other')",
            name="ck_timetable_exceptions_kind",
        ),
        sa.CheckConstraint("ends_on >= starts_on", name="ck_timetable_exceptions_range"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_timetable_exceptions_user_range",
        "timetable_exceptions",
        ["user_id", "starts_on", "ends_on"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_timetable_exceptions_user_range", table_name="timetable_exceptions")
    op.drop_table("timetable_exceptions")
