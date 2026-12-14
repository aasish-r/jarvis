"""Holdings migration up/down on a scratch DB (#359)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_16_finance_rule_undo"
REVISION = "2026_11_16_finance_holdings"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'holdings.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def test_holdings_migration_follows_the_rule_undo_migration():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    revision = script.get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == PARENT_REVISION


def test_holdings_migration_up_and_down(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert "finance_holdings" not in inspect(engine).get_table_names()

    command.upgrade(config, REVISION)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"finance_holdings", "finance_cas_statements"} <= tables
    settings_columns = {c["name"] for c in inspector.get_columns("finance_settings")}
    assert {"cas_depository_password_encrypted", "cas_rta_password_encrypted"} <= settings_columns
    holding_columns = {c["name"] for c in inspector.get_columns("finance_holdings")}
    assert {
        "statement_id",
        "source_record_id",
        "cas_kind",
        "name",
        "isin",
        "kind",
        "units",
        "price",
        "value_minor",
        "account_ref",
        "holding_form",
        "as_of",
    } <= holding_columns
    uniques = inspector.get_unique_constraints("finance_cas_statements")
    assert any(u["column_names"] == ["source_record_id"] for u in uniques)

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    assert "finance_holdings" not in inspector.get_table_names()
    assert "finance_cas_statements" not in inspector.get_table_names()
    settings_columns = {c["name"] for c in inspector.get_columns("finance_settings")}
    assert not settings_columns & {
        "cas_depository_password_encrypted",
        "cas_rta_password_encrypted",
    }
