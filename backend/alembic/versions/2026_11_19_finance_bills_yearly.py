"""Money: Bills grow up (#519)

Additive. ``finance_bills`` gains ``yearly`` recurrence (the check constraint is
widened), ``payee_match_key`` (how paying Expenses attach), ``benefit_rule``
(nullable JSON, read later by #520) and ``renewal_prompt`` (``on`` | ``never``,
read later by #521). Existing Bills keep their behaviour: no key means nothing
attaches, ``on`` is the default.

Revision ID: 2026_11_19_finance_bills_yearly
Revises: 2026_11_19_finance_cashback
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_19_finance_bills_yearly"
down_revision: str | Sequence[str] | None = "2026_11_19_finance_cashback"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("finance_bills") as batch:
        batch.add_column(sa.Column("payee_match_key", sa.String(length=200), nullable=True))
        batch.add_column(sa.Column("benefit_rule", sa.JSON(), nullable=True))
        batch.add_column(
            sa.Column("renewal_prompt", sa.String(length=10), server_default="on", nullable=False)
        )
        batch.drop_constraint("ck_finance_bills_recurrence", type_="check")
        batch.create_check_constraint(
            "ck_finance_bills_recurrence", "recurrence IN ('none', 'monthly', 'yearly')"
        )
        batch.create_check_constraint(
            "ck_finance_bills_renewal_prompt", "renewal_prompt IN ('on', 'never')"
        )


def downgrade() -> None:
    op.execute("UPDATE finance_bills SET recurrence = 'monthly' WHERE recurrence = 'yearly'")
    with op.batch_alter_table("finance_bills") as batch:
        batch.drop_constraint("ck_finance_bills_renewal_prompt", type_="check")
        batch.drop_constraint("ck_finance_bills_recurrence", type_="check")
        batch.create_check_constraint(
            "ck_finance_bills_recurrence", "recurrence IN ('none', 'monthly')"
        )
        batch.drop_column("renewal_prompt")
        batch.drop_column("benefit_rule")
        batch.drop_column("payee_match_key")
