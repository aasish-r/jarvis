"""add memories: durable facts the Assistant remembers (#290, T1)

One owned row per fact, in the user's own words, with provenance
(``source_message_id``) and an optional *weekly recurrence* that describes when
the fact happens. ``next_occurrence`` is derived on read (ADR-0008) and has no
column here. Purely additive: no existing table or row changes.

Revision ID: 2026_10_27_memories
Revises: 2026_10_27_task_quota
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_27_memories"
down_revision: str | Sequence[str] | None = "2026_10_27_task_quota"
branch_labels = None
depends_on = None

CATEGORY_CHECK = "category IN ('person', 'schedule', 'preference', 'home', 'other')"
SOURCE_CHECK = "source IN ('user_stated', 'journal_extracted')"
STATUS_CHECK = "status IN ('active', 'forgotten')"


def upgrade() -> None:
    op.create_table(
        "memories",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("text", sa.String(length=500), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False, server_default="other"),
        sa.Column("schedule", sa.JSON(), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=False, server_default="user_stated"),
        sa.Column("source_message_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("forgotten_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.CheckConstraint(CATEGORY_CHECK, name="ck_memories_category"),
        sa.CheckConstraint(SOURCE_CHECK, name="ck_memories_source"),
        sa.CheckConstraint(STATUS_CHECK, name="ck_memories_status"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["source_message_id"], ["messages.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    # The list/digest reads the active set for one owner, newest first.
    op.create_index(
        "ix_memories_user_status_updated",
        "memories",
        ["user_id", "status", "updated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_memories_user_status_updated", table_name="memories")
    op.drop_table("memories")
