"""Rule-undo migration up/down on a scratch DB (#357)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_16_finance_email_extraction"
REVISION = "2026_11_16_finance_rule_undo"
COLUMNS = {"id", "user_id", "rule_id", "rule_before", "rows", "expires_at", "created_at"}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'rule_undo.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def test_rule_undo_migration_is_a_head_with_the_richer_ledger_parent():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    revision = script.get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == PARENT_REVISION


def test_rule_undo_migration_up_and_down(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert "finance_rule_undos" not in inspect(engine).get_table_names()

    command.upgrade(config, REVISION)
    inspector = inspect(engine)
    assert {c["name"] for c in inspector.get_columns("finance_rule_undos")} == COLUMNS
    assert "ix_finance_rule_undos_user" in {
        index["name"] for index in inspector.get_indexes("finance_rule_undos")
    }

    command.downgrade(config, PARENT_REVISION)
    assert "finance_rule_undos" not in inspect(engine).get_table_names()
