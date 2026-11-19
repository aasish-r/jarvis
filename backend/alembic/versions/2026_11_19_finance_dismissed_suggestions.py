"""Money: dismissed Suggested Bills (#533)

Additive. ``finance_dismissed_suggestions`` holds the payee keys an owner turned
down as "Not a bill"; the recurring detector skips them. No existing table changes.

Revision ID: 2026_11_19_finance_dismissed_suggestions
Revises: 2026_11_19_finance_value_links
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_19_finance_dismissed_suggestions"
down_revision: str | Sequence[str] | None = "2026_11_19_finance_value_links"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "finance_dismissed_suggestions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("payee_match_key", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "payee_match_key", name="uq_finance_dismissed_suggestion"),
    )


def downgrade() -> None:
    op.drop_table("finance_dismissed_suggestions")
