"""Migration up/down for ADR-0064: a planner slot can be deleted.

Upgrading adds ``status_before_delete`` and lets ``status`` be ``deleted``
without losing the table's partial unique indexes (the one running session, one
occurrence per series start) in the SQLite batch rebuild. Downgrading removes
deleted rows with their links and feedback, then tightens the constraint again.
No app session and no network.
"""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_12_14_finance_candidate_stated_time"
REVISION = "2026_12_16_slot_delete"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "slot-delete.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def _index_sql(engine) -> dict[str, str]:
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = :t"),
            {"t": "time_blocks"},
        ).all()
    return {name: (sql or "") for name, sql in rows}


def _insert_block(connection, block_id: str, status: str, starts_at: str) -> None:
    connection.execute(
        text(
            "INSERT INTO time_blocks "
            "(id, user_id, title, block_type, life_area, source, starts_at, status) "
            "VALUES (:id, 'u1', 'Focus session', 'focus', 'work', 'manual', :starts, :status)"
        ),
        {"id": block_id, "status": status, "starts": starts_at},
    )


def test_the_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert REVISION in {revision.revision for revision in script.walk_revisions()}
    assert script.get_heads() == [REVISION]


def test_upgrade_allows_deleted_and_keeps_the_partial_indexes(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    upgrade_cached(config, PARENT_REVISION)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id, email, password_hash, name, preferences) "
                "VALUES ('u1', 'u1@example.com', 'x', 'U', '{}')"
            )
        )
        _insert_block(connection, "kept", "done", "2026-12-14 11:01:00.000000")

    command.upgrade(config, REVISION)

    columns = {column["name"] for column in inspect(engine).get_columns("time_blocks")}
    assert "status_before_delete" in columns
    indexes = _index_sql(engine)
    assert "WHERE" in indexes["uq_time_blocks_user_in_progress"].upper()
    assert "WHERE" in indexes["uq_time_blocks_series_start"].upper()
    with engine.begin() as connection:
        _insert_block(connection, "gone", "deleted", "2026-12-15 11:00:00.000000")
        _insert_block(connection, "running", "in_progress", "2026-12-16 09:00:00.000000")
        connection.execute(
            text(
                "INSERT INTO session_feedback (id, user_id, time_block_id, focus_rating) "
                "VALUES ('f1', 'u1', 'gone', 3)"
            )
        )
        status = connection.execute(
            text("SELECT status FROM time_blocks WHERE id = 'kept'")
        ).scalar_one()
    assert status == "done"
    # Still one running session per user.
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_block(connection, "second", "in_progress", "2026-12-16 10:00:00.000000")

    command.downgrade(config, PARENT_REVISION)

    with engine.connect() as connection:
        ids = set(connection.execute(text("SELECT id FROM time_blocks")).scalars())
        feedback = connection.execute(text("SELECT count(*) FROM session_feedback")).scalar_one()
    assert ids == {"kept", "running"}
    assert feedback == 0
    assert "status_before_delete" not in {
        column["name"] for column in inspect(engine).get_columns("time_blocks")
    }
    indexes = _index_sql(engine)
    assert "WHERE" in indexes["uq_time_blocks_user_in_progress"].upper()
    assert "WHERE" in indexes["uq_time_blocks_series_start"].upper()
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_block(connection, "again", "deleted", "2026-12-15 12:00:00.000000")
