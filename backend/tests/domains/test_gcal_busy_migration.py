"""Migration up/down for the cached calendar busy rollup (#169, M1).

Mirrors ``test_telegram_migration.py``: migrate a scratch DB to the parent
revision, then to head, assert the additive schema is there, and downgrade to
prove the rollback is real. No app session and no network.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_03_drop_telegram_tables"
BUSY_REVISION = "2026_10_20_gcal_busy_cache"
BUSY_TABLES = {"gcal_busy_days", "gcal_busy_intervals"}
CACHE_COLUMNS = {"cache_synced_at", "cache_sync_error"}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "gcal-busy-cache.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def test_gcal_busy_cache_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {rev.revision for rev in script.walk_revisions()}
    assert BUSY_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_gcal_busy_cache_migration_creates_and_drops(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    inspector = inspect(engine)

    upgrade_cached(config, PARENT_REVISION)
    assert BUSY_TABLES.isdisjoint(set(inspector.get_table_names()))
    assert CACHE_COLUMNS.isdisjoint(c["name"] for c in inspector.get_columns("gcal_connections"))

    command.upgrade(config, "head")
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) >= BUSY_TABLES
    assert {c["name"] for c in inspector.get_columns("gcal_connections")} >= CACHE_COLUMNS

    day_columns = {c["name"] for c in inspector.get_columns("gcal_busy_days")}
    assert {"user_id", "local_date", "timezone", "busy_seconds", "event_count"} <= day_columns
    interval_columns = {c["name"] for c in inspector.get_columns("gcal_busy_intervals")}
    assert {"user_id", "local_date", "starts_at", "ends_at", "all_day"} <= interval_columns
    # The cache stores source identity, never calendar content.
    assert {"summary", "title", "description"}.isdisjoint(interval_columns)

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    assert BUSY_TABLES.isdisjoint(set(inspector.get_table_names()))
    assert CACHE_COLUMNS.isdisjoint(c["name"] for c in inspector.get_columns("gcal_connections"))
