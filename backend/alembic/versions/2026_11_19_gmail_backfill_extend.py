"""finance gmail connections: the one-time backward backfill extension

``backfill_extend_before`` is set while the running backfill is the 24-month
extension (#523): it reads ``[backfill_window_start, backfill_extend_before)``
from bank / card senders only. Nullable, so existing rows are untouched.

Revision ID: 2026_11_19_gmail_backfill_extend
Revises: 2026_11_19_memory_money_value
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_19_gmail_backfill_extend"
down_revision: str | Sequence[str] | None = "2026_11_19_memory_money_value"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("finance_gmail_connections") as batch:
        batch.add_column(sa.Column("backfill_extend_before", sa.Date(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("finance_gmail_connections") as batch:
        batch.drop_column("backfill_extend_before")
