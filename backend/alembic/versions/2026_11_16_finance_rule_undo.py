"""Money T7: one-shot undo snapshots for payee-rule application (#357)

Additive only: a small owner-scoped ``finance_rule_undos`` table (the id is the
undo token) holding the prior state of the rows a rule changed and of the rule
itself, consumed on use and expired after 24 hours.

Revision ID: 2026_11_16_finance_rule_undo
Revises: 2026_11_16_finance_email_extraction
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_16_finance_rule_undo"
down_revision: str | Sequence[str] | None = "2026_11_16_finance_email_extraction"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "finance_rule_undos",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("rule_id", sa.String(length=36), nullable=False),
        sa.Column("rule_before", sa.JSON(), nullable=True),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_finance_rule_undos_user", "finance_rule_undos", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_finance_rule_undos_user", table_name="finance_rule_undos")
    op.drop_table("finance_rule_undos")
