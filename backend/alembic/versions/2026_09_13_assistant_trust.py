"""add assistant trust spine: destructive toggle, pending actions, undo records

Revision ID: 2026_09_13_assistant_trust
Revises: 2026_09_12_message_view_references
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_13_assistant_trust"
down_revision: str | Sequence[str] | None = "2026_09_12_message_view_references"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_settings",
        sa.Column(
            "allow_destructive_actions",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )

    op.create_table(
        "pending_actions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("capability_name", sa.String(length=100), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pending_actions_user_id", "pending_actions", ["user_id"])
    op.create_index("ix_pending_actions_conversation_id", "pending_actions", ["conversation_id"])

    op.create_table(
        "assistant_actions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("message_id", sa.String(length=36), nullable=True),
        sa.Column("capability_name", sa.String(length=100), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("undo_capability_name", sa.String(length=100), nullable=True),
        sa.Column("undo_params", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assistant_actions_user_id", "assistant_actions", ["user_id"])
    op.create_index(
        "ix_assistant_actions_conversation_id", "assistant_actions", ["conversation_id"]
    )
    op.create_index("ix_assistant_actions_message_id", "assistant_actions", ["message_id"])


def downgrade() -> None:
    op.drop_index("ix_assistant_actions_message_id", table_name="assistant_actions")
    op.drop_index("ix_assistant_actions_conversation_id", table_name="assistant_actions")
    op.drop_index("ix_assistant_actions_user_id", table_name="assistant_actions")
    op.drop_table("assistant_actions")

    op.drop_index("ix_pending_actions_conversation_id", table_name="pending_actions")
    op.drop_index("ix_pending_actions_user_id", table_name="pending_actions")
    op.drop_table("pending_actions")

    op.drop_column("user_settings", "allow_destructive_actions")
