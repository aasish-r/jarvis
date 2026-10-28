"""journal extraction receipts for auto-created writes (#308, T8)

One owned row per journal extraction run that materialized records, so the
Journal can show what Jarvis added and undo it. The table is additive and empty
on upgrade: pre-existing derived rows stay as they are, they simply have no
receipt to show.

Revision ID: 2026_10_28_journal_extraction_receipts
Revises: 2026_10_27_memory_enabled
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_28_journal_extraction_receipts"
down_revision: str | Sequence[str] | None = "2026_10_27_memory_enabled"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "extraction_receipts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("source", sa.String(length=50), nullable=False),
        sa.Column("input_source_id", sa.String(length=36), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column(
            "suggestion_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("undone_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["input_source_id"], ["input_sources.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_extraction_receipts_user_source",
        "extraction_receipts",
        ["user_id", "input_source_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_extraction_receipts_user_source", table_name="extraction_receipts"
    )
    op.drop_table("extraction_receipts")
