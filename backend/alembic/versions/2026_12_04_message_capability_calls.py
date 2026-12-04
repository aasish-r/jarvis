"""add capability_calls to messages (#564)

Revision ID: 2026_12_04_message_capability_calls
Revises: 2026_12_04_finance_investment_account_4522
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_12_04_message_capability_calls"
down_revision: str | Sequence[str] | None = "2026_12_04_finance_investment_account_4522"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("capability_calls", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("messages") as batch_op:
        batch_op.drop_column("capability_calls")
