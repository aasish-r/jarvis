"""Requeue card statements locked before the unlock resolver (#543; tracker #2)

A card statement locked before #543 has no ``waiting_on``. With no card attached it
is in no ``statement_unlock`` bell item and no answer requeues it, and the pass reads
only ``pending`` rows, so it stayed ``needs_password`` for good (80 in production,
HDFC and ICICI, back to Dec 2024). A later pass that can name nothing to wait on
leaves the same shape (JSON ``null``).

Every locked card statement that records nothing to wait on goes back to
``pending``; the next passes (newest first) try it with the owner's saved facts and,
still locked, record what it waits on so the bell can ask. The old note pointed at a
Money settings password field that no longer exists, so it is cleared. Downgrade is
a no-op: a requeued statement is simply read again.

Revision ID: 2026_12_04_requeue_pre543_card_statements
Revises: 2026_12_04_finance_salary_settings
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_12_04_requeue_pre543_card_statements"
down_revision: str | Sequence[str] | None = "2026_12_04_finance_salary_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE finance_card_statements "
            "SET status = 'pending', waiting_on = NULL, note = NULL "
            "WHERE status IN ('needs_password', 'wrong_password') "
            "AND (waiting_on IS NULL OR waiting_on = 'null')"
        )
    )


def downgrade() -> None:
    pass
