"""Migration up/down for the declared timetable table (#195, M6).

Mirrors the other domain migration tests: migrate a scratch DB to the parent
revision, then to head, assert the additive schema is there, and downgrade to
prove the rollback is real. No app session and no network.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_20_coaching_commitments"
TIMETABLE_REVISION = "2026_10_20_routine_windows"
TABLE = "routine_windows"
COLUMNS = {
    "id",
    "user_id",
    "created_at",
    "updated_at",
    "kind",
    "source",
    "weekdays",
    "start_time",
    "duration_minutes",
}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "routine-windows.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def test_timetable_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {rev.revision for rev in script.walk_revisions()}
    assert TIMETABLE_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_timetable_migration_creates_and_drops(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    inspector = inspect(engine)

    upgrade_cached(config, PARENT_REVISION)
    assert TABLE not in set(inspector.get_table_names())

    command.upgrade(config, "head")
    inspector = inspect(engine)
    assert TABLE in set(inspector.get_table_names())
    columns = {column["name"] for column in inspector.get_columns(TABLE)}
    assert columns >= COLUMNS
    # Structure only: the timetable stores recurrence, never instants or labels.
    assert {"starts_at", "title", "notes"}.isdisjoint(columns)
    index_names = {index["name"] for index in inspector.get_indexes(TABLE)}
    assert "ix_routine_windows_user_kind_source" in index_names

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    assert TABLE not in set(inspector.get_table_names())
    # Earlier domains are untouched by this migration.
    assert {"coaching_commitments", "sleep_logs"} <= set(inspector.get_table_names())
