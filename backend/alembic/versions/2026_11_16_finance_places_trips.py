"""Money T11: places and trips (#361)

Additive only. ``finance_settings`` gains the optional ``home_city`` override
(NULL: inferred from the owner's spending) and ``finance_transactions`` gains
``trip_opt_out``, set when the owner removes a row's derived trip tag so the
trip never puts it back.

Revision ID: 2026_11_16_finance_places_trips
Revises: 2026_11_16_finance_holdings
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_16_finance_places_trips"
down_revision: str | Sequence[str] | None = "2026_11_16_finance_holdings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("finance_settings") as batch:
        batch.add_column(sa.Column("home_city", sa.String(length=120), nullable=True))
    with op.batch_alter_table("finance_transactions") as batch:
        batch.add_column(
            sa.Column("trip_opt_out", sa.Boolean(), server_default="0", nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("finance_transactions") as batch:
        batch.drop_column("trip_opt_out")
    with op.batch_alter_table("finance_settings") as batch:
        batch.drop_column("home_city")
