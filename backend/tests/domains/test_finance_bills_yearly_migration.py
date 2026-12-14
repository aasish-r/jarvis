"""Bills-grow-up migration up/down on a scratch DB (#519)."""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_19_finance_cashback"
REVISION = "2026_11_19_finance_bills_yearly"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'bills.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _insert_bill(connection, bill_id: str, recurrence: str) -> None:
    connection.execute(
        text(
            "INSERT INTO finance_bills (id, user_id, name, amount_minor, due_on, recurrence,"
            " is_active, currency, created_at, updated_at) VALUES (:id, 'u', 'Netflix', 49900,"
            " '2026-12-01', :recurrence, 1, 'INR', '2026-11-19', '2026-11-19')"
        ),
        {"id": bill_id, "recurrence": recurrence},
    )


def test_the_migration_is_the_single_head():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_up_adds_the_columns_and_allows_yearly_and_down_reverses(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    with engine.begin() as connection:
        _insert_bill(connection, "old", "monthly")

    command.upgrade(config, REVISION)
    columns = {c["name"] for c in inspect(engine).get_columns("finance_bills")}
    assert {"payee_match_key", "benefit_rule", "renewal_prompt"} <= columns
    with engine.begin() as connection:
        _insert_bill(connection, "fee", "yearly")
        rows = connection.execute(
            text("SELECT id, renewal_prompt, payee_match_key FROM finance_bills ORDER BY id")
        ).all()
    assert [tuple(row) for row in rows] == [("fee", "on", None), ("old", "on", None)]
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_bill(connection, "bad", "weekly")

    command.downgrade(config, PARENT_REVISION)
    columns = {c["name"] for c in inspect(engine).get_columns("finance_bills")}
    assert not {"payee_match_key", "benefit_rule", "renewal_prompt"} & columns
    with engine.begin() as connection:
        recurrences = dict(
            connection.execute(text("SELECT id, recurrence FROM finance_bills")).all()
        )
    assert recurrences == {"old": "monthly", "fee": "monthly"}
