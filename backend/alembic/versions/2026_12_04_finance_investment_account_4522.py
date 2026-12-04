"""HDFC ••4522 is where the owner sends money to invest: Invested, not Moved (tracker #3)

Jarvis discovered HDFC Bank ••4522 as one of the owner's bank accounts from the
debit alerts of their HDFC savings, which name it as the payee. It never had a
balance, so it showed ₹0 in "Money in bank", and every payment to it counted as
money Moved between their own accounts (or, for the ones booked before the account
existed, as Spent). The owner: "4522 is an account I send money to for
investments. It is not my account."

For each owner, the live HDFC ••4522 **bank** account that never had a balance and
has nothing booked on it (it is only ever the other side; a merged credit leg is
already soft-deleted) becomes an ``investment`` account: never part of Available.
Then every live, posted, captured debit the owner never edited that went to it —
a transfer whose ``counter_account_id`` is that account, or a row on a bank or card
whose title, payee or merchant names ••4522 as an account (``A/c x4522``) — is
retyped ``investment`` the way ``own_money.classify`` books it today: counterparty
"<name> ••4522", ``counter_account_id`` set, My share the whole amount. One row
per payment, on the sending account: each rupee leaves it once and is Invested
once. Not archived: archiving would take the rows out of every total.

Matched by bank, digits and kind, never by id. Downgrade is a no-op: the retyped
rows cannot be told from investments booked after the fix.

Revision ID: 2026_12_04_finance_investment_account_4522
Revises: 2026_12_04_finance_upi_card_rows
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_12_04_finance_investment_account_4522"
down_revision: str | Sequence[str] | None = "2026_12_04_finance_upi_card_rows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LAST4 = "4522"
# Mirrors ``capture.accounts.institution_key`` ("HDFC" is "HDFC Bank"), frozen here.
_NOISE = {"bank", "ltd", "limited", "the", "of", "india", "co", "corporation", "small", "finance"}
# Mirrors ``own_money.names_last4``: the digits shown as an account number, frozen here.
_NAMES_LAST4 = re.compile(
    r"(?:[x*•]{2,}[\s\-]*|\b(?:a/?c|acct|account|card|supercard|cc|ending)\b"
    rf"[\s:.#\-]*(?:no\.?\s*)?(?:[x*•][\s\-]*)*)(?<!\d){_LAST4}(?!\d)",
    re.IGNORECASE,
)


def _bank_key(name: str | None) -> str:
    tokens = re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).split()
    return " ".join(token for token in tokens if token not in _NOISE)


def _only_the_other_side(conn, account_id: str) -> bool:
    """Nothing is booked on the account itself and nothing else is attached to it."""
    checks = (
        "SELECT COUNT(*) FROM finance_transactions "
        "WHERE account_id = :account AND deleted_at IS NULL",
        "SELECT COUNT(*) FROM finance_bills WHERE account_id = :account",
        "SELECT COUNT(*) FROM finance_card_statements WHERE account_id = :account",
        "SELECT COUNT(*) FROM finance_loan_reports WHERE account_id = :account",
    )
    return all(
        conn.execute(sa.text(sql), {"account": account_id}).scalar_one() == 0 for sql in checks
    )


def _sent_to(conn, account) -> list[str]:
    """The owner's posted, captured, un-edited debits that went to the account."""
    rows = conn.execute(
        sa.text(
            "SELECT t.id, t.counter_account_id, t.title, t.counterparty, t.merchant "
            "FROM finance_transactions t JOIN finance_accounts a ON a.id = t.account_id "
            "WHERE t.user_id = :user AND t.deleted_at IS NULL AND t.status = 'posted' "
            "AND t.source = 'gmail' AND t.user_edited = :no "
            "AND t.direction IN ('transfer', 'expense') AND t.account_id != :account "
            "AND a.kind IN ('bank', 'credit_card') AND a.user_id = :user "
            "AND (t.counter_account_id = :account OR t.counter_account_id IS NULL)"
        ),
        {"user": account.user_id, "account": account.id, "no": False},
    ).all()
    return [
        row.id
        for row in rows
        if row.counter_account_id == account.id
        or any(
            _NAMES_LAST4.search(text or "") for text in (row.title, row.counterparty, row.merchant)
        )
    ]


def upgrade() -> None:
    conn = op.get_bind()
    candidates = conn.execute(
        sa.text(
            "SELECT id, user_id, name, institution, last4 FROM finance_accounts "
            "WHERE is_archived = :no AND kind = 'bank' AND last4 = :last4 "
            "AND balance_as_of IS NULL AND balance_minor = 0"
        ),
        {"no": False, "last4": _LAST4},
    ).all()
    accounts = [row for row in candidates if _bank_key(row.institution) == "hdfc"]
    for account in accounts:
        if not _only_the_other_side(conn, account.id):
            continue
        conn.execute(
            sa.text(
                "UPDATE finance_accounts SET kind = 'investment', "
                "updated_at = CURRENT_TIMESTAMP WHERE id = :account"
            ),
            {"account": account.id},
        )
        platform = f"{account.name} ••{account.last4}"
        for row_id in _sent_to(conn, account):
            conn.execute(
                sa.text(
                    "UPDATE finance_transactions SET direction = 'investment', "
                    "counterparty = :platform, counter_account_id = :account, "
                    "my_share_minor = amount_minor, updated_at = CURRENT_TIMESTAMP "
                    "WHERE id = :row"
                ),
                {"platform": platform, "account": account.id, "row": row_id},
            )


def downgrade() -> None:
    pass
