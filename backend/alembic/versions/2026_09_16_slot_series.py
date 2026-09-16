"""add recurring slot series

Revision ID: 2026_09_16_slot_series
Revises: 2026_09_13_merge_assistant_heads
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_16_slot_series"
down_revision: str | Sequence[str] | None = "2026_09_13_merge_assistant_heads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "slot_series",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("block_type", sa.String(length=50), nullable=False),
        sa.Column("life_area", sa.String(length=20), nullable=False, server_default="personal"),
        sa.Column("effort_category", sa.String(length=50), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("goal_id", sa.String(length=36), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=False, server_default="manual"),
        sa.Column("freq", sa.String(length=20), nullable=False),
        sa.Column("interval", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("dow_mask", sa.String(length=7), nullable=True),
        sa.Column("month_day", sa.Integer(), nullable=True),
        sa.Column("count", sa.Integer(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("materialized_through", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["goal_id"], ["goals.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_slot_series_user_start", "slot_series", ["user_id", "start_date"])

    with op.batch_alter_table("time_blocks") as batch:
        batch.add_column(sa.Column("series_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(
            "fk_time_blocks_series_id",
            "slot_series",
            ["series_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index("ix_time_blocks_series_id", "time_blocks", ["series_id"])
    op.create_index(
        "uq_time_blocks_series_start",
        "time_blocks",
        ["series_id", "starts_at"],
        unique=True,
        sqlite_where=sa.text("series_id IS NOT NULL"),
        postgresql_where=sa.text("series_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_time_blocks_series_start", table_name="time_blocks")
    op.drop_index("ix_time_blocks_series_id", table_name="time_blocks")
    with op.batch_alter_table("time_blocks") as batch:
        batch.drop_constraint("fk_time_blocks_series_id", type_="foreignkey")
        batch.drop_column("series_id")
    op.drop_index("ix_slot_series_user_start", table_name="slot_series")
    op.drop_table("slot_series")
