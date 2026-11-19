"""Migration up/down for the assistant-memory foundation (#290, T1+T2).

Runs a scratch SQLite DB to the parent revision, then through both memory
migrations: the ``memories`` table (check constraints, server defaults, index)
and the ``memory_enabled`` pause switch on ``user_settings`` (backfilled true for
existing rows). Each step downgrades back to prove the rollback is real.
"""

import json
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command

PARENT_REVISION = "2026_10_27_task_quota"
MEMORY_REVISION = "2026_10_27_memories"
MEMORY_ENABLED_REVISION = "2026_10_27_memory_enabled"

EXPECTED_COLUMNS = {
    "id",
    "user_id",
    "text",
    "category",
    "schedule",
    "source",
    "source_message_id",
    "status",
    "forgotten_at",
    "created_at",
    "updated_at",
}
EXPECTED_CHECK_CONSTRAINTS = {
    "ck_memories_category",
    "ck_memories_source",
    "ck_memories_status",
}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "memory.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def _tables(engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _columns(engine, table: str) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(table)}


def _insert_user(connection) -> None:
    connection.execute(
        text(
            "INSERT INTO users (id, email, password_hash, name, preferences, timezone) "
            "VALUES ('user-1', 'memory@example.com', 'hash', 'Memory', '{}', 'Asia/Kolkata')"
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


def _insert_memory(connection) -> None:
    connection.execute(
        text(
            "INSERT INTO memories (id, user_id, text, schedule) "
            "VALUES ('memory-1', 'user-1', 'The maid comes Tuesdays', :schedule)"
        ),
        {"schedule": json.dumps({"weekdays": [1], "time": "10:00"})},
    )


def test_memory_migrations_are_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {revision.revision for revision in script.walk_revisions()}
    assert MEMORY_REVISION in revisions
    assert MEMORY_ENABLED_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_memories_table_migrates_up_and_down(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    command.upgrade(config, PARENT_REVISION)
    assert "memories" not in _tables(engine)
    assert "memory_enabled" not in _columns(engine, "user_settings")
    with engine.begin() as connection:
        _insert_user(connection)

    command.upgrade(config, MEMORY_REVISION)
    assert "memories" in _tables(engine)
    inspector = inspect(engine)
    assert {column["name"] for column in inspector.get_columns("memories")} == EXPECTED_COLUMNS
    assert EXPECTED_CHECK_CONSTRAINTS.issubset(
        {constraint["name"] for constraint in inspector.get_check_constraints("memories")}
    )
    assert {"ix_memories_user_status_updated"}.issubset(
        {index["name"] for index in inspector.get_indexes("memories")}
    )

    # Server defaults make raw inserts (a future backfill/import) sensible.
    with engine.begin() as connection:
        _insert_memory(connection)
    with engine.begin() as connection:
        row = connection.execute(
            text(
                "SELECT category, source, status, forgotten_at, schedule "
                "FROM memories WHERE id = 'memory-1'"
            )
        ).one()
    assert row.category == "other"
    assert row.source == "user_stated"
    assert row.status == "active"
    assert row.forgotten_at is None
    assert json.loads(row.schedule) == {"weekdays": [1], "time": "10:00"}

    # The check constraints are live, not decorative.
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memories (id, user_id, text, category) "
                "VALUES ('memory-2', 'user-1', 'Bad', 'bogus')"
            )
        )

    command.downgrade(config, PARENT_REVISION)
    assert "memories" not in _tables(engine)


def test_memory_enabled_switch_backfills_true_and_downgrades(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    command.upgrade(config, PARENT_REVISION)
    with engine.begin() as connection:
        _insert_user(connection)

    command.upgrade(config, MEMORY_ENABLED_REVISION)
    assert "memory_enabled" in _columns(engine, "user_settings")
    with engine.begin() as connection:
        raw = connection.execute(
            text("SELECT memory_enabled FROM user_settings WHERE id = 'settings-1'")
        ).scalar_one()
    # Existing rows are backfilled on: pausing is opt-out, and it never deletes data.
    assert raw == 1

    command.downgrade(config, MEMORY_REVISION)
    assert "memory_enabled" not in _columns(engine, "user_settings")
    assert "memories" in _tables(engine)

    command.downgrade(config, PARENT_REVISION)
    assert "memories" not in _tables(engine)


MONEY_REVISION = "2026_11_19_memory_money_value"


def test_money_value_migration_up_and_down(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    command.upgrade(config, MEMORY_ENABLED_REVISION)
    with engine.begin() as connection:
        _insert_user(connection)
        _insert_memory(connection)

    command.upgrade(config, MONEY_REVISION)
    assert {"source_ref_type", "source_ref_id"} <= _columns(engine, "memories")
    assert "ix_memories_user_source_ref" in {
        index["name"] for index in inspect(engine).get_indexes("memories")
    }
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memories (id, user_id, text, category, source, "
                "source_ref_type, source_ref_id) VALUES ('memory-money', 'user-1', "
                "'Pays 2x for gifts', 'money', 'finance_note', 'finance_transaction', 'tx-1')"
            )
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memories (id, user_id, text, source) "
                "VALUES ('memory-bad', 'user-1', 'Bad', 'bogus')"
            )
        )

    command.downgrade(config, MEMORY_ENABLED_REVISION)
    assert not {"source_ref_type", "source_ref_id"} & _columns(engine, "memories")
    with engine.begin() as connection:
        ids = {row.id for row in connection.execute(text("SELECT id FROM memories"))}
    assert ids == {"memory-1"}  # the finance-note fact is dropped, the rest survives
