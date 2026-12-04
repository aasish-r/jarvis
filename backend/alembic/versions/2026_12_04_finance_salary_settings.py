"""Finance salary (#558): what Available's "after salary" adds on payday.

``finance_settings.salary_minor`` / ``salary_seen_on`` / ``salary_stated``: the salary
learned from the bank balance notices (the rise around payday no booked row explains)
or told to the Assistant (stated). Nothing is backfilled: the balance-notice backfill
learns it on its next run.

Revision ID: 2026_12_04_finance_salary_settings
Revises: 2026_12_04_focus_coaching
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_12_04_finance_salary_settings"
down_revision: str | Sequence[str] | None = "2026_12_04_focus_coaching"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("finance_settings") as batch:
        batch.add_column(sa.Column("salary_minor", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("salary_seen_on", sa.Date(), nullable=True))
        batch.add_column(
            sa.Column("salary_stated", sa.Boolean(), nullable=False, server_default="0")
        )


def downgrade() -> None:
    with op.batch_alter_table("finance_settings") as batch:
        batch.drop_column("salary_stated")
        batch.drop_column("salary_seen_on")
        batch.drop_column("salary_minor")
