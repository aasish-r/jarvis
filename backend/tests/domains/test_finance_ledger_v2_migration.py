"""Richer-ledger migration up/down on a scratch DB (#352).

Migrates to the migration's parent (``PARENT_REVISION``), seeds a row in the
old shape, upgrades and
asserts the additive columns, the widened vocabularies, the payee-rule table and
that the partial ``external_ref`` index stays partial. The downgrade maps the new
vocabulary back onto the old one (an investment account returns archived, so it
never joins Available) so a rollback cannot fail on live data.
"""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_16_finance_gmail_capture"
REVISION = "2026_11_16_finance_richer_ledger"

TRANSACTION_COLUMNS = {
    "title",
    "tags",
    "counterparty",
    "counter_account_id",
    "place",
    "review_question",
    "review_options",
    "user_edited",
}
ACCOUNT_COLUMNS = {"discovered", "balance_as_of"}
RULE_COLUMNS = {
    "id",
    "user_id",
    "match_key",
    "label",
    "head_id",
    "direction",
    "tags",
    "title",
    "created_at",
    "updated_at",
}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'finance_v2.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _seed_old_shape(engine) -> None:
    with engine.begin() as conn:
        # Raw SQLite connections leave foreign keys unenforced, so the owner
        # row is not needed to exercise the finance tables' own constraints.
        conn.execute(
            text(
                "INSERT INTO finance_accounts (id, user_id, name, kind) "
                "VALUES ('a1', 'u1', 'HDFC', 'bank')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO finance_transactions (id, user_id, occurred_on, amount_minor, "
                "my_share_minor, direction, source, external_ref) "
                "VALUES ('t1', 'u1', '2026-11-10', 100, 100, 'expense', 'sms', 'ref-1')"
            )
        )


def test_richer_ledger_migration_is_the_single_head():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert REVISION in {rev.revision for rev in script.walk_revisions()}
    assert len(script.get_heads()) == 1


def test_richer_ledger_migration_up_and_down(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    _seed_old_shape(engine)

    command.upgrade(config, REVISION)
    inspector = inspect(engine)
    tx_columns = {column["name"] for column in inspector.get_columns("finance_transactions")}
    assert tx_columns >= TRANSACTION_COLUMNS
    account_columns = {column["name"] for column in inspector.get_columns("finance_accounts")}
    assert account_columns >= ACCOUNT_COLUMNS
    assert "finance_payee_rules" in inspector.get_table_names()
    assert {c["name"] for c in inspector.get_columns("finance_payee_rules")} == RULE_COLUMNS
    assert "uq_finance_payee_rules_user_key" in {
        constraint["name"] for constraint in inspector.get_unique_constraints("finance_payee_rules")
    }
    tx_fks = inspector.get_foreign_keys("finance_transactions")
    assert any(
        fk["referred_table"] == "finance_accounts"
        and fk["constrained_columns"] == ["counter_account_id"]
        for fk in tx_fks
    )

    # Existing rows survive with safe defaults.
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT user_edited, title, external_ref FROM finance_transactions")
        ).one()
        assert row == (0, None, "ref-1")
        assert conn.execute(text("SELECT discovered FROM finance_accounts")).scalar_one() == 0

    # The new vocabulary is accepted; the partial idempotency index is still
    # unique for a set external_ref and still ignores NULLs.
    with engine.begin() as conn:
        conn.execute(text("UPDATE finance_accounts SET kind = 'investment'"))
        conn.execute(
            text(
                "INSERT INTO finance_transactions (id, user_id, occurred_on, amount_minor, "
                "my_share_minor, direction, source) "
                "VALUES ('t2', 'u1', '2026-11-11', 500, 500, 'investment', 'manual'), "
                "('t3', 'u1', '2026-11-11', 500, 500, 'expense', 'manual')"
            )
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO finance_transactions (id, user_id, occurred_on, amount_minor, "
                "my_share_minor, direction, source, external_ref) "
                "VALUES ('t4', 'u1', '2026-11-11', 1, 1, 'expense', 'sms', 'ref-1')"
            )
        )
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text("UPDATE finance_transactions SET direction = 'bogus' WHERE id = 't3'"))
    index = next(
        index
        for index in inspect(engine).get_indexes("finance_transactions")
        if index["name"] == "uq_finance_transactions_user_source_ref"
    )
    assert index["unique"]
    with engine.connect() as conn:
        index_sql = conn.execute(
            text(
                "SELECT sql FROM sqlite_master WHERE type = 'index' "
                "AND name = 'uq_finance_transactions_user_source_ref'"
            )
        ).scalar_one()
    assert "WHERE external_ref IS NOT NULL" in index_sql

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    assert "finance_payee_rules" not in inspector.get_table_names()
    tx_columns = {column["name"] for column in inspector.get_columns("finance_transactions")}
    assert TRANSACTION_COLUMNS.isdisjoint(tx_columns)
    account_columns = {column["name"] for column in inspector.get_columns("finance_accounts")}
    assert ACCOUNT_COLUMNS.isdisjoint(account_columns)
    with engine.connect() as conn:
        directions = dict(
            conn.execute(text("SELECT id, direction FROM finance_transactions")).tuples().all()
        )
        assert directions == {"t1": "expense", "t2": "transfer", "t3": "expense"}
        assert conn.execute(text("SELECT kind, is_archived FROM finance_accounts")).one() == (
            "bank",
            1,
        )
    assert "uq_finance_transactions_user_source_ref" in {
        index["name"] for index in inspector.get_indexes("finance_transactions")
    }
