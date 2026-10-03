"""drop telegram tables

Retire #133: the Telegram rail code is being removed, so the tables it owned
are no longer read or written. This drops only the Telegram-owned tables:

- ``telegram_link_tokens`` (account linking one-time codes)
- ``task_outbound_messages`` (chat/message -> task reply mapping)
- ``pending_telegram_actions`` (TTL'd action confirmations)

Shared tables — notably ``input_sources`` and the extraction tables — are
deliberately kept: the journal (and tasks, goals, sleep, mental, health,
events, nutrition, fitness, suggestions, learnings, audit) still depend on
them.

Revision ID: 2026_10_03_drop_telegram_tables
Revises: 2026_10_03_pending_action_items
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_03_drop_telegram_tables"
down_revision: str | Sequence[str] | None = "2026_10_03_pending_action_items"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index(
        op.f("ix_pending_telegram_actions_user_id"), table_name="pending_telegram_actions"
    )
    op.drop_table("pending_telegram_actions")

    op.drop_index(op.f("ix_task_outbound_messages_user_id"), table_name="task_outbound_messages")
    op.drop_index(op.f("ix_task_outbound_messages_task_id"), table_name="task_outbound_messages")
    op.drop_index(op.f("ix_task_outbound_messages_chat_id"), table_name="task_outbound_messages")
    op.drop_table("task_outbound_messages")

    op.drop_index(op.f("ix_telegram_link_tokens_token"), table_name="telegram_link_tokens")
    op.drop_table("telegram_link_tokens")


def downgrade() -> None:
    op.create_table(
        "telegram_link_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("token", sa.String(length=10), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_telegram_link_tokens_token"),
        "telegram_link_tokens",
        ["token"],
        unique=True,
    )

    op.create_table(
        "task_outbound_messages",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("chat_id", sa.String(length=64), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chat_id", "message_id", name="uq_task_outbound_chat_message"),
    )
    op.create_index(
        op.f("ix_task_outbound_messages_chat_id"),
        "task_outbound_messages",
        ["chat_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_task_outbound_messages_task_id"),
        "task_outbound_messages",
        ["task_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_task_outbound_messages_user_id"),
        "task_outbound_messages",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "pending_telegram_actions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("staged_attachment_ids", sa.JSON(), nullable=False),
        sa.Column("chat_id", sa.String(length=64), nullable=False),
        sa.Column("telegram_message_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_pending_telegram_actions_user_id"),
        "pending_telegram_actions",
        ["user_id"],
        unique=False,
    )
