"""UPI spends on a bank account that is really a RuPay credit card move to the card (#4).

Before the fix, a UPI payment made with a RuPay credit card discovered a bank account
with the card's digits beside the card itself (production: HDFC Bank ••1308, 280 UPI
spends, never a balance, beside HDFC Bank Credit Card ••1308). The migration moves
such a bank account's rows to the card and archives it, only when everything on it
is a captured UPI spend; every other account is left alone.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_12_04_requeue_pre543_card_statements"
REVISION = "2026_12_04_finance_upi_card_rows"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'upi-card.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _account(conn, id, kind, institution, last4, *, user="u1", balance_as_of=None) -> None:
    conn.execute(
        text(
            "INSERT INTO finance_accounts (id, user_id, name, kind, institution, last4, "
            "balance_minor, is_archived, discovered, balance_as_of) "
            "VALUES (:id, :user, :name, :kind, :institution, :last4, 0, 0, 0, :as_of)"
        ),
        {
            "id": id,
            "user": user,
            "name": institution,
            "kind": kind,
            "institution": institution,
            "last4": last4,
            "as_of": balance_as_of,
        },
    )


def _row(
    conn, id, account, *, mail_kind="upi_alert", direction="expense", user="u1", edited=False
) -> None:
    conn.execute(
        text(
            "INSERT INTO finance_source_records (id, user_id, source, external_message_id, kind) "
            "VALUES (:id, :user, 'gmail', :id, :mail_kind)"
        ),
        {"id": f"rec-{id}", "user": user, "mail_kind": mail_kind},
    )
    conn.execute(
        text(
            "INSERT INTO finance_transactions (id, user_id, occurred_on, amount_minor, "
            "my_share_minor, currency, direction, account_id, source, status, user_edited) "
            "VALUES (:id, :user, '2025-06-01', 5600, 5600, 'INR', :direction, :account, "
            "'gmail', 'posted', :edited)"
        ),
        {"id": id, "user": user, "direction": direction, "account": account, "edited": edited},
    )
    conn.execute(
        text(
            "INSERT INTO finance_capture_candidates (id, user_id, source, source_record_id, "
            "status, kind, account_id, transaction_id) "
            "VALUES (:id, :user, 'gmail', :record, 'auto_posted', 'expense', :account, :row)"
        ),
        {"id": f"cand-{id}", "user": user, "record": f"rec-{id}", "account": account, "row": id},
    )


def _where(url: str) -> tuple[dict[str, str], dict[str, str], dict[str, bool]]:
    with create_engine(url).connect() as conn:
        rows = dict(conn.execute(text("SELECT id, account_id FROM finance_transactions")).all())
        candidates = dict(
            conn.execute(
                text("SELECT transaction_id, account_id FROM finance_capture_candidates")
            ).all()
        )
        archived = {
            id: bool(flag)
            for id, flag in conn.execute(text("SELECT id, is_archived FROM finance_accounts"))
        }
    return rows, candidates, archived


def test_the_migration_is_the_single_head_after_the_card_statement_requeue():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_upi_spends_on_a_card_shaped_bank_account_move_to_the_card(tmp_path):
    config, url = _config(tmp_path)
    upgrade_cached(config, PARENT_REVISION)
    with create_engine(url).begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        # The production shape: a bank account with the card's digits, UPI spends only.
        _account(conn, "bank-1308", "bank", "HDFC Bank", "1308")
        _account(conn, "card-1308", "credit_card", "HDFC", "1308")  # "HDFC" is "HDFC Bank"
        _row(conn, "upi-1", "bank-1308")
        _row(conn, "upi-2", "bank-1308")
        _row(conn, "card-1", "card-1308", mail_kind="card_alert")
        # Another owner's card with the same digits never takes these rows.
        _account(conn, "other-card-1308", "credit_card", "HDFC Bank", "1308", user="u2")
        # A real bank account: it has had a balance.
        _account(conn, "bank-2222", "bank", "HDFC Bank", "2222", balance_as_of="2026-07-06")
        _account(conn, "card-2222", "credit_card", "HDFC Bank", "2222")
        _row(conn, "kept-balance", "bank-2222")
        # A bank alert or a credit on it says it is a bank account.
        _account(conn, "bank-3333", "bank", "HDFC Bank", "3333")
        _account(conn, "card-3333", "credit_card", "HDFC Bank", "3333")
        _row(conn, "upi-3333", "bank-3333")
        _row(conn, "neft-3333", "bank-3333", mail_kind="bank_alert")
        _account(conn, "bank-4444", "bank", "HDFC Bank", "4444")
        _account(conn, "card-4444", "credit_card", "HDFC Bank", "4444")
        _row(conn, "credit-4444", "bank-4444", direction="income")
        # Same digits at another bank: a different instrument.
        _account(conn, "bank-5555", "bank", "ICICI Bank", "5555")
        _account(conn, "card-5555", "credit_card", "HDFC Bank", "5555")
        _row(conn, "upi-5555", "bank-5555")
        # No card with its digits: nothing to move it to.
        _account(conn, "bank-6666", "bank", "HDFC Bank", "6666")
        _row(conn, "upi-6666", "bank-6666")
        # A row the owner edited is the owner's own record: the account is left alone.
        _account(conn, "bank-7777", "bank", "HDFC Bank", "7777")
        _account(conn, "card-7777", "credit_card", "HDFC Bank", "7777")
        _row(conn, "upi-7777", "bank-7777")
        _row(conn, "edited-7777", "bank-7777", edited=True)

    command.upgrade(config, REVISION)

    rows, candidates, archived = _where(url)
    assert rows["upi-1"] == rows["upi-2"] == rows["card-1"] == "card-1308"
    assert candidates["upi-1"] == candidates["upi-2"] == "card-1308"
    assert archived["bank-1308"] and not archived["card-1308"]
    assert not archived["other-card-1308"]
    kept = {
        "kept-balance": "bank-2222",
        "upi-3333": "bank-3333",
        "neft-3333": "bank-3333",
        "credit-4444": "bank-4444",
        "upi-5555": "bank-5555",
        "upi-6666": "bank-6666",
        "upi-7777": "bank-7777",
        "edited-7777": "bank-7777",
    }
    for row, account in kept.items():
        assert rows[row] == candidates[row] == account
        assert not archived[account]

    # Downgrade is a no-op; a second upgrade finds nothing left to move.
    command.downgrade(config, PARENT_REVISION)
    command.upgrade(config, REVISION)
    assert _where(url) == (rows, candidates, archived)
