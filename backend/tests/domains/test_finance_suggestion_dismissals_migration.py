"""Dismissed-suggestion migration up/down on a scratch DB (#533)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_19_finance_value_links"
REVISION = "2026_11_19_finance_dismissed_suggestions"
COLUMNS = {"id", "user_id", "payee_match_key", "created_at"}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'dismissed.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def test_dismissed_suggestions_migration_follows_value_links():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    revision = script.get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == PARENT_REVISION


def test_dismissed_suggestions_migration_up_and_down(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert "finance_dismissed_suggestions" not in inspect(engine).get_table_names()

    command.upgrade(config, REVISION)
    inspector = inspect(engine)
    assert {c["name"] for c in inspector.get_columns("finance_dismissed_suggestions")} == COLUMNS
    assert any(
        set(u["column_names"]) == {"user_id", "payee_match_key"}
        for u in inspector.get_unique_constraints("finance_dismissed_suggestions")
    )

    command.downgrade(config, PARENT_REVISION)
    assert "finance_dismissed_suggestions" not in inspect(engine).get_table_names()
