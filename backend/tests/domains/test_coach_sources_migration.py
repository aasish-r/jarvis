"""Coach-consent migration (M2, #171): additive only, up and down on a scratch DB."""

from __future__ import annotations

import json
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_20_gcal_busy_cache"
DEFAULT_COACH_SOURCES = {
    "journal": True,
    "calendar_timetable": True,
    "activity_health": False,
    "cycle": False,
}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "coach-sources.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def _columns(engine: Engine, table: str) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(table)}


def test_coach_sources_migration_is_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1


def test_migration_backfills_defaults_and_removes_the_column_on_downgrade(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert "coach_sources" not in _columns(engine, "user_settings")

    # A settings row that exists before M2 gets the conservative default.
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id, email, password_hash, name, preferences, timezone) "
                "VALUES ('user-1', 'consent@example.com', 'hash', 'Consent', '{}', 'Asia/Kolkata')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO user_settings (id, user_id, push_level, enabled_widgets, "
                "rail_collapsed_by_page, created_at, updated_at) "
                "VALUES ('settings-1', 'user-1', 3, '[]', '{}', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )

    command.upgrade(config, "head")
    assert "coach_sources" in _columns(engine, "user_settings")
    with engine.begin() as connection:
        raw = connection.execute(
            text("SELECT coach_sources FROM user_settings WHERE id = 'settings-1'")
        ).scalar_one()
    assert json.loads(raw) == DEFAULT_COACH_SOURCES

    command.downgrade(config, PARENT_REVISION)
    assert "coach_sources" not in _columns(engine, "user_settings")
