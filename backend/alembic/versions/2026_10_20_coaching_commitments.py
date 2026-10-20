"""add the coaching commitment object

#176: one row per promise — what the user said, where it came from, the typed
thing it hangs off, its separate due/check-back local dates, the status and the
eight-value reason, provenance, and the signal-state columns from #173. Additive
only; no backfill (there is no earlier promise store).

Revision ID: 2026_10_20_coaching_commitments
Revises: 2026_10_20_sleep_evidence
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_coaching_commitments"
down_revision: str | Sequence[str] | None = "2026_10_20_sleep_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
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
    op.create_index(
        "ix_coaching_commitments_ref", "coaching_commitments", ["ref_type", "ref_id"]
    )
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


def downgrade() -> None:
    op.drop_index(
        "ix_coaching_commitments_user_status_check", table_name="coaching_commitments"
    )
    op.drop_index("ix_coaching_commitments_user_origin", table_name="coaching_commitments")
    op.drop_index(
        "ix_coaching_commitments_source_message", table_name="coaching_commitments"
    )
    op.drop_index("ix_coaching_commitments_ref", table_name="coaching_commitments")
    op.drop_table("coaching_commitments")
