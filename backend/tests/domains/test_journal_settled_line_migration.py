"""A settled note remembers its settling line (#549 T10)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_28_pending_action_resolution"
REVISION = "2026_11_28_journal_note_settled_line"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'settled_line.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _columns(url: str) -> set[str]:
    return {c["name"] for c in inspect(create_engine(url)).get_columns("journal_notes")}


def test_the_migration_follows_the_resolution_column_with_one_head():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_settled_line_is_added_and_removed(tmp_path):
    config, url = _config(tmp_path)
    upgrade_cached(config, PARENT_REVISION)
    assert "settled_line" not in _columns(url)
    command.upgrade(config, REVISION)
    assert "settled_line" in _columns(url)
    command.downgrade(config, PARENT_REVISION)
    assert "settled_line" not in _columns(url)
