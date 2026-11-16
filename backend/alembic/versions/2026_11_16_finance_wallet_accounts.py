"""Money: wallet accounts for FASTag tolls (#354)

Additive only. ``finance_accounts.kind`` also allows ``wallet``: a FASTag, the
account a toll is paid from, identified by the vehicle's last four digits. A
wallet's balance is never money on hand in Available.

Revision ID: 2026_11_16_finance_wallet_accounts
Revises: 2026_11_16_finance_places_trips
"""

from collections.abc import Sequence

from alembic import op

revision: str = "2026_11_16_finance_wallet_accounts"
down_revision: str | Sequence[str] | None = "2026_11_16_finance_places_trips"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_KINDS = "kind IN ('bank', 'credit_card', 'investment')"
_NEW_KINDS = "kind IN ('bank', 'credit_card', 'investment', 'wallet')"


def upgrade() -> None:
    with op.batch_alter_table("finance_accounts") as batch:
        batch.drop_constraint("ck_finance_accounts_kind", type_="check")
        batch.create_check_constraint("ck_finance_accounts_kind", _NEW_KINDS)


def downgrade() -> None:
    # A wallet must not become money on hand: it returns as an archived bank.
    op.execute("UPDATE finance_accounts SET kind = 'bank', is_archived = 1 WHERE kind = 'wallet'")
    with op.batch_alter_table("finance_accounts") as batch:
        batch.drop_constraint("ck_finance_accounts_kind", type_="check")
        batch.create_check_constraint("ck_finance_accounts_kind", _OLD_KINDS)
