"""The soft-delete migration adds ``deleted_at`` and its downgrade removes it (#576)."""

from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_12_13_user_settings_surfaces"
REVISION = "2026_12_14_soft_delete_health_goals_notes"
TABLES = ("health_issues", "goals", "goal_progress", "notes")


def _columns(url: str, table: str) -> set[str]:
    return {c["name"] for c in inspect(create_engine(url)).get_columns(table)}


def test_upgrade_adds_deleted_at_and_downgrade_drops_it(tmp_path: Path):
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'soft_delete.db'}"
    config.set_main_option("sqlalchemy.url", url)

    upgrade_cached(config, PARENT_REVISION)
    for table in TABLES:
        assert "deleted_at" not in _columns(url, table)

    command.upgrade(config, REVISION)
    for table in TABLES:
        assert "deleted_at" in _columns(url, table)

    command.downgrade(config, PARENT_REVISION)
    for table in TABLES:
        assert "deleted_at" not in _columns(url, table)
