"""HDFC ••4522 becomes an investment account and money sent to it is Invested (#3).

Production: HDFC Bank ••4522 was discovered as a bank account from the savings
account's own debit alerts, never had a balance, and the payments to it counted as
money Moved (or Spent, for the ones booked before it existed). The owner sends money
there to invest it. The migration makes it ``investment`` kind and retypes the
captured, un-edited debits that went to it; everything else is left alone.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_12_04_finance_upi_card_rows"
REVISION = "2026_12_04_finance_investment_account_4522"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'investment-4522.db'}"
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
    conn,
    id,
    account,
    *,
    direction="transfer",
    counter=None,
    title=None,
    payee=None,
    user="u1",
    edited=False,
    status="posted",
    source="gmail",
    deleted=None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO finance_transactions (id, user_id, occurred_on, amount_minor, "
            "my_share_minor, currency, direction, account_id, counter_account_id, counterparty, "
            "title, source, status, user_edited, deleted_at) "
            "VALUES (:id, :user, '2026-06-02', 10000000, :share, 'INR', :direction, :account, "
            ":counter, :payee, :title, :source, :status, :edited, :deleted)"
        ),
        {
            "id": id,
            "user": user,
            "share": 10_000_000 if direction != "expense" else 2_500_000,
            "direction": direction,
            "account": account,
            "counter": counter,
            "payee": payee,
            "title": title,
            "source": source,
            "status": status,
            "edited": edited,
            "deleted": deleted,
        },
    )


def _state(url: str) -> tuple[dict, dict]:
    with create_engine(url).connect() as conn:
        rows = {
            row.id: (row.direction, row.counterparty, row.counter_account_id, row.my_share_minor)
            for row in conn.execute(
                text(
                    "SELECT id, direction, counterparty, counter_account_id, my_share_minor "
                    "FROM finance_transactions"
                )
            )
        }
        kinds = dict(conn.execute(text("SELECT id, kind FROM finance_accounts")).all())
    return rows, kinds


def test_the_migration_is_the_single_head_after_the_upi_card_rows():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_money_sent_to_hdfc_4522_becomes_invested_once(tmp_path):
    config, url = _config(tmp_path)
    upgrade_cached(config, PARENT_REVISION)
    with create_engine(url).begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        # The production shape: savings ••9556 sends money to ••4522, only ever the other side.
        _account(conn, "sav-9556", "bank", "HDFC Bank", "9556", balance_as_of="2026-07-06")
        _account(conn, "inv-4522", "bank", "HDFC", "4522")  # "HDFC" is "HDFC Bank"
        _row(conn, "imps", "sav-9556", counter="inv-4522", title="IMPS transfer to A/c x4522")
        _row(conn, "rtgs", "sav-9556", counter="inv-4522", title="RTGS transfer to the owner")
        # Booked as spending before the account existed: it names the account.
        _row(conn, "early", "sav-9556", direction="expense", title="IMPS to own HDFC A/c x4522")
        _row(conn, "payee", "sav-9556", direction="expense", payee="account ending xxxx4522")
        # The merged credit leg on ••4522 stays deleted.
        _row(conn, "leg", "inv-4522", deleted="2026-11-19 20:00:06")
        # Left alone: the owner's edit, a waiting row, a manual row, a shop number,
        # a transfer to another own account, ordinary spending.
        _row(conn, "edited", "sav-9556", counter="inv-4522", edited=True)
        _row(conn, "waiting", "sav-9556", counter="inv-4522", status="needs_review")
        _row(conn, "manual", "sav-9556", counter="inv-4522", source="manual")
        _row(conn, "shop", "sav-9556", direction="expense", title="Shop No 4522")
        _account(conn, "ippb-1002", "bank", "India Post Payments Bank", "1002")
        _row(conn, "moved", "sav-9556", counter="ippb-1002", title="IMPS to A/c x1002")
        _row(conn, "spent", "sav-9556", direction="expense", title="Swiggy")
        # Another owner's ••4522 that has a balance is a real bank account.
        _account(conn, "u2-4522", "bank", "HDFC Bank", "4522", user="u2", balance_as_of="2026-07")
        _account(conn, "u2-sav", "bank", "HDFC Bank", "1111", user="u2")
        _row(conn, "u2-move", "u2-sav", counter="u2-4522", user="u2")
        # Same digits at another bank: a different account.
        _account(conn, "icici-4522", "bank", "ICICI Bank", "4522", user="u3")

    command.upgrade(config, REVISION)

    rows, kinds = _state(url)
    assert kinds["inv-4522"] == "investment"
    assert kinds["sav-9556"] == kinds["u2-4522"] == kinds["icici-4522"] == "bank"
    invested = ("investment", "HDFC ••4522", "inv-4522", 10_000_000)
    assert rows["imps"] == rows["rtgs"] == rows["early"] == rows["payee"] == invested
    for kept in ("edited", "waiting", "manual", "leg", "moved", "u2-move"):
        assert rows[kept][0] == "transfer", kept
    assert rows["shop"][0] == rows["spent"][0] == "expense"
    assert rows["shop"][2] is None

    # Downgrade is a no-op; a second upgrade changes nothing.
    command.downgrade(config, PARENT_REVISION)
    command.upgrade(config, REVISION)
    assert _state(url) == (rows, kinds)


def test_an_account_with_rows_on_it_is_left_alone(tmp_path):
    config, url = _config(tmp_path)
    upgrade_cached(config, PARENT_REVISION)
    with create_engine(url).begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        _account(conn, "sav-9556", "bank", "HDFC Bank", "9556")
        _account(conn, "hdfc-4522", "bank", "HDFC Bank", "4522")
        _row(conn, "on-it", "hdfc-4522", direction="expense", title="Swiggy")
        _row(conn, "to-it", "sav-9556", counter="hdfc-4522")

    command.upgrade(config, REVISION)

    rows, kinds = _state(url)
    assert kinds["hdfc-4522"] == "bank"
    assert rows["to-it"][0] == "transfer"
