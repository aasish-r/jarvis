"""Money: loan reports fit any lender (#541, ADR-0057)

Additive only. A lender report is now read by the model and grounded by code, so
``finance_loan_reports`` holds what any lender states, not one lender's layout:
``lender`` widens to the DKIM signer's display name ("Bajaj Finserv"); new nullable
``lender_name`` (the name the report states), ``loan_kind`` (checked), ``emi_minor``,
``next_due_on``, ``interest_rate_percent`` and ``facts_json`` (grounded
``{label, value}`` pairs read only by the Assistant). Existing columns and statuses
are unchanged. Downgrade drops the new columns and narrows ``lender`` (truncating).

Revision ID: 2026_11_20_finance_loan_reports_generic
Revises: 2026_11_20_finance_loan_accounts
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_20_finance_loan_reports_generic"
down_revision: str | Sequence[str] | None = "2026_11_20_finance_loan_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Mirrors ``LOAN_KINDS`` in ``app/domains/finance/capture/models.py``.
_LOAN_KINDS = (
    "securities",
    "home",
    "personal",
    "vehicle",
    "education",
    "gold",
    "business",
    "credit_line",
    "other",
)
_KIND_CHECK = "loan_kind IN (" + ", ".join(f"'{k}'" for k in _LOAN_KINDS) + ")"
_NEW_COLUMNS = (
    "lender_name",
    "loan_kind",
    "emi_minor",
    "next_due_on",
    "interest_rate_percent",
    "facts_json",
)


def upgrade() -> None:
    with op.batch_alter_table("finance_loan_reports") as batch:
        batch.alter_column(
            "lender",
            existing_type=sa.String(length=16),
            type_=sa.String(length=80),
            existing_nullable=False,
        )
        batch.add_column(sa.Column("lender_name", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("loan_kind", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("emi_minor", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("next_due_on", sa.Date(), nullable=True))
        batch.add_column(sa.Column("interest_rate_percent", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("facts_json", sa.JSON(), nullable=True))
        batch.create_check_constraint("ck_finance_loan_reports_kind", _KIND_CHECK)


def downgrade() -> None:
    op.execute("UPDATE finance_loan_reports SET lender = substr(lender, 1, 16)")
    with op.batch_alter_table("finance_loan_reports") as batch:
        batch.drop_constraint("ck_finance_loan_reports_kind", type_="check")
        for column in reversed(_NEW_COLUMNS):
            batch.drop_column(column)
        batch.alter_column(
            "lender",
            existing_type=sa.String(length=80),
            type_=sa.String(length=16),
            existing_nullable=False,
        )
