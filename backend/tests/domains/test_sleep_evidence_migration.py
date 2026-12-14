"""Migration up/down for the sleep-evidence tables (#194, M4).

Mirrors `test_gcal_busy_migration.py`: migrate a scratch DB to the parent
revision, then to head, assert the additive schema is there, and downgrade to
prove the rollback is real. No app session and no network.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_20_coaching_signal_state"
SLEEP_REVISION = "2026_10_20_sleep_evidence"
SLEEP_TABLES = {
    "sleep_evidence_sessions",
    "sleep_activity_windows",
    "sleep_device_windows",
}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "sleep-evidence.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def test_sleep_evidence_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {rev.revision for rev in script.walk_revisions()}
    assert SLEEP_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_sleep_evidence_migration_creates_and_drops(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    inspector = inspect(engine)

    upgrade_cached(config, PARENT_REVISION)
    assert SLEEP_TABLES.isdisjoint(set(inspector.get_table_names()))
    assert "sleep_logs" in set(inspector.get_table_names())

    command.upgrade(config, "head")
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) >= SLEEP_TABLES
    session_columns = {c["name"] for c in inspector.get_columns("sleep_evidence_sessions")}
    assert {"source_id", "started_at", "ended_at", "source_label", "stage_minutes"} <= (
        session_columns
    )
    activity_columns = {c["name"] for c in inspector.get_columns("sleep_activity_windows")}
    assert {"started_at", "ended_at", "kind"} <= activity_columns
    window_columns = {c["name"] for c in inspector.get_columns("sleep_device_windows")}
    assert {"started_at", "ended_at", "source", "confidence", "evidence"} <= window_columns
    # Derived windows only: the cache never stores titles or raw event streams.
    assert {"title", "summary", "transitions"}.isdisjoint(window_columns)

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    assert SLEEP_TABLES.isdisjoint(set(inspector.get_table_names()))
    # The manual/declared sleep log table is untouched by this migration.
    assert "sleep_logs" in set(inspector.get_table_names())
