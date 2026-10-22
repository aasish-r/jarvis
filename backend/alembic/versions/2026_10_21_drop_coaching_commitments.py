"""drop the coaching commitment object

The product decision: a promise is just a task, so the Commitment concept is
deleted. This migration removes the rows that pointed at it (dispositions,
signal state, delivery events, pending check-back suggestions) before dropping
``coaching_commitments`` and its two references from the weekly-review tables.
``weekly_summaries.promises`` is dropped too: there is no separate promise view
any more.

Revision ID: 2026_10_21_drop_coaching_commitments
Revises: 2026_10_20_weekly_review
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_21_drop_coaching_commitments"
down_revision: str | Sequence[str] | None = "2026_10_20_weekly_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Rows first: they reference the object that is about to disappear.
    op.execute("DELETE FROM coaching_dispositions WHERE ref_type = 'commitment'")
    op.execute("DELETE FROM coaching_signal_state WHERE kind = 'commitment_due'")
    op.execute("DELETE FROM coaching_delivery_events WHERE kind = 'commitment_due'")
    op.execute("DELETE FROM suggestions WHERE type = 'coaching_check_back' AND status = 'pending'")

    # The two foreign keys go with their columns; batch mode recreates the
    # SQLite tables without them.
    with op.batch_alter_table("coach_weekly_reviews") as batch:
        batch.drop_column("commitment_id")
    with op.batch_alter_table("coach_behaviour_contracts") as batch:
        batch.drop_column("commitment_id")
    with op.batch_alter_table("weekly_summaries") as batch:
        batch.drop_column("promises")

    op.drop_index("ix_coaching_commitments_ref", table_name="coaching_commitments")
    op.drop_index("ix_coaching_commitments_source_message", table_name="coaching_commitments")
    op.drop_index("ix_coaching_commitments_user_origin", table_name="coaching_commitments")
    op.drop_index("ix_coaching_commitments_user_status_check", table_name="coaching_commitments")
    op.drop_table("coaching_commitments")


def downgrade() -> None:
    """Recreate the empty commitment structure; resolves and history are gone."""
    op.create_table(
        "coaching_commitments",
        sa.Column("what", sa.Text(), nullable=False),
        sa.Column("origin", sa.String(length=20), nullable=False),
        sa.Column("ref_type", sa.String(length=20), nullable=True),
        sa.Column("ref_id", sa.String(length=64), nullable=True),
        sa.Column("due_at", sa.Date(), nullable=True),
        sa.Column("check_back_at", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("replaced_by", sa.String(length=36), nullable=True),
        sa.Column("confidence", sa.Integer(), nullable=True),
        sa.Column("source_message_id", sa.String(length=36), nullable=True),
        sa.Column("source_id", sa.String(length=36), nullable=True),
        sa.Column("source_quote", sa.Text(), nullable=True),
        sa.Column("source_date", sa.Date(), nullable=True),
        sa.Column("last_raised_at", sa.DateTime(), nullable=True),
        sa.Column("raised_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_outcome", sa.String(length=32), nullable=True),
        sa.Column("suppressed_until", sa.DateTime(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('open', 'kept', 'moved', 'dropped')",
            name="ck_coaching_commitments_status",
        ),
        sa.CheckConstraint(
            "origin IN ('conversation', 'journal', 'slot', 'task')",
            name="ck_coaching_commitments_origin",
        ),
        sa.ForeignKeyConstraint(["replaced_by"], ["coaching_commitments.id"]),
        sa.ForeignKeyConstraint(["source_message_id"], ["messages.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_coaching_commitments_ref", "coaching_commitments", ["ref_type", "ref_id"])
    op.create_index(
        "ix_coaching_commitments_source_message",
        "coaching_commitments",
        ["source_message_id"],
    )
    op.create_index(
        "ix_coaching_commitments_user_origin", "coaching_commitments", ["user_id", "origin"]
    )
    op.create_index(
        "ix_coaching_commitments_user_status_check",
        "coaching_commitments",
        ["user_id", "status", "check_back_at"],
    )

    with op.batch_alter_table("coach_weekly_reviews") as batch:
        batch.add_column(sa.Column("commitment_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(
            "fk_coach_weekly_reviews_commitment_id",
            "coaching_commitments",
            ["commitment_id"],
            ["id"],
            ondelete="SET NULL",
        )
    with op.batch_alter_table("coach_behaviour_contracts") as batch:
        batch.add_column(sa.Column("commitment_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(
            "fk_coach_behaviour_contracts_commitment_id",
            "coaching_commitments",
            ["commitment_id"],
            ["id"],
            ondelete="SET NULL",
        )
    with op.batch_alter_table("weekly_summaries") as batch:
        batch.add_column(sa.Column("promises", sa.JSON(), nullable=False, server_default="[]"))
