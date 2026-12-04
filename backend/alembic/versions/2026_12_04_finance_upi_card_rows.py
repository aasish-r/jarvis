"""UPI spends booked on a bank account that is really a RuPay credit card (tracker #4)

Before the fix, a UPI payment made with a RuPay credit card ("debited from your HDFC
Bank RuPay Credit Card XX1308") took its account kind from the mail kind
(``upi_alert`` → bank), so discovery made a bank account with the card's digits
beside the card the card alerts found. In production: HDFC Bank ••1308 (bank, 280
UPI spends, never a balance) beside HDFC Bank Credit Card ••1308 (97 card spends).

For each owner, a live **bank** account and a live **credit card** at the same
bank with the same last-4 are that defect only when everything on the bank account
says so: it never had a balance, every row on it is a captured spend (an expense
from Gmail the owner never edited, no transfer leg pointing at it), every alert behind them
is a UPI alert, and no bill, card statement or loan report names it. Then its rows
and their capture candidates move to the card and the bank account is archived
(never re-discovered; restorable from Money settings). Anything else is left alone.
Matched by kind, bank and digits, never by id. Downgrade is a no-op: the moved rows
cannot be told from the card's own UPI rows afterwards.

Revision ID: 2026_12_04_finance_upi_card_rows
Revises: 2026_12_04_requeue_pre543_card_statements
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_12_04_finance_upi_card_rows"
down_revision: str | Sequence[str] | None = "2026_12_04_requeue_pre543_card_statements"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Mirrors ``capture.accounts.institution_key`` ("HDFC" is "HDFC Bank"), frozen here.
_NOISE = {"bank", "ltd", "limited", "the", "of", "india", "co", "corporation", "small", "finance"}


def _bank_key(name: str | None) -> str:
    tokens = re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).split()
    return " ".join(token for token in tokens if token not in _NOISE)


def _count(conn, sql: str, account_id: str) -> int:
    return conn.execute(sa.text(sql), {"account": account_id}).scalar_one()


def _only_upi_spends(conn, bank_id: str) -> bool:
    """Everything on the bank account is a captured UPI spend, and nothing else names it."""
    rows = _count(
        conn, "SELECT COUNT(*) FROM finance_transactions WHERE account_id = :account", bank_id
    )
    if rows == 0:
        return False
    checks = (
        # A row that is not a captured spend is the owner's or a transfer's: leave it.
        "SELECT COUNT(*) FROM finance_transactions WHERE account_id = :account "
        "AND (direction != 'expense' OR source != 'gmail' OR counter_account_id IS NOT NULL "
        "OR user_edited IS TRUE)",
        # Every alert behind the account is a UPI alert.
        "SELECT COUNT(*) FROM finance_capture_candidates c "
        "LEFT JOIN finance_source_records r ON r.id = c.source_record_id "
        "WHERE c.account_id = :account AND (r.kind IS NULL OR r.kind != 'upi_alert')",
        "SELECT COUNT(*) FROM finance_transactions WHERE counter_account_id = :account",
        "SELECT COUNT(*) FROM finance_bills WHERE account_id = :account",
        "SELECT COUNT(*) FROM finance_card_statements WHERE account_id = :account",
        "SELECT COUNT(*) FROM finance_loan_reports WHERE account_id = :account",
    )
    return all(_count(conn, sql, bank_id) == 0 for sql in checks)


def upgrade() -> None:
    conn = op.get_bind()
    accounts = conn.execute(
        sa.text(
            "SELECT id, user_id, kind, institution, last4, balance_as_of FROM finance_accounts "
            "WHERE is_archived = :no AND kind IN ('bank', 'credit_card') AND last4 IS NOT NULL"
        ),
        {"no": False},
    ).all()
    for bank in (row for row in accounts if row.kind == "bank" and row.balance_as_of is None):
        key = _bank_key(bank.institution)
        cards = [
            row
            for row in accounts
            if row.kind == "credit_card"
            and row.user_id == bank.user_id
            and row.last4 == bank.last4
            and key
            and _bank_key(row.institution) == key
        ]
        if len(cards) != 1 or not _only_upi_spends(conn, bank.id):
            continue
        moved = {"bank": bank.id, "card": cards[0].id}
        conn.execute(
            sa.text(
                "UPDATE finance_transactions SET account_id = :card, "
                "updated_at = CURRENT_TIMESTAMP WHERE account_id = :bank"
            ),
            moved,
        )
        conn.execute(
            sa.text(
                "UPDATE finance_capture_candidates SET account_id = :card, "
                "updated_at = CURRENT_TIMESTAMP WHERE account_id = :bank"
            ),
            moved,
        )
        conn.execute(
            sa.text(
                "UPDATE finance_accounts SET is_archived = :yes, archived_at = CURRENT_TIMESTAMP, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = :bank"
            ),
            {"bank": bank.id, "yes": True},
        )


def downgrade() -> None:
    pass
