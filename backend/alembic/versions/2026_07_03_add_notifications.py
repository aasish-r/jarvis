"""add notifications tables

Revision ID: notifications_foundation_20260703
Revises: add_goal_id_to_time_blocks_20260703
Create Date: 2026-07-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "notifications_foundation_20260703"
down_revision: str | Sequence[str] | None = "add_goal_id_to_time_blocks_20260703"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notification_channels",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("token", sa.Text(), nullable=False),
        sa.Column("platform", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "token", name="uq_notification_channels_user_token"),
    )
    op.create_index("ix_notification_channels_user", "notification_channels", ["user_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("deep_link", sa.Text(), nullable=True),
        sa.Column("send_at", sa.DateTime(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("ref_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_ref_id", "notifications", ["ref_id"])
    op.create_index("ix_notifications_status_send_at", "notifications", ["status", "send_at"])


def downgrade() -> None:
    op.drop_index("ix_notifications_status_send_at", table_name="notifications")
    op.drop_index("ix_notifications_ref_id", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_notification_channels_user", table_name="notification_channels")
    op.drop_table("notification_channels")
