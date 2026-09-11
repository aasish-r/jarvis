"""add limitations for unmet Assistant intents

Revision ID: 2026_09_13_limitations
Revises: 2026_09_12_message_view_references
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_13_limitations"
down_revision: str | Sequence[str] | None = "2026_09_12_message_view_references"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "limitations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("intent", sa.Text(), nullable=False),
        sa.Column("normalized_intent", sa.Text(), nullable=False),
        sa.Column("capability_key", sa.String(length=128), nullable=True),
        sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    # Developer review lists open Limitations by frequency: most-requested first.
    op.create_index(
        "ix_limitations_user_status_count",
        "limitations",
        ["user_id", "status", "count"],
    )


def downgrade() -> None:
    op.drop_index("ix_limitations_user_status_count", table_name="limitations")
    op.drop_table("limitations")
