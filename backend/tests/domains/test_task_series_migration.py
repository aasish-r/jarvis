"""Migration up/down for the task series anchor (#240).

Mirrors ``test_tasks_board_migration.py``: migrate a scratch DB to the parent
revision, insert a historical task, migrate to head, prove the additive schema
including the deliberate unique index that counts soft-deleted rows, then
downgrade to prove the rollback is real. There is no backfill: a task that
existed before the migration keeps ``series_id``/``auto_skipped_at`` NULL.
"""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_24_item_reasons"
SERIES_REVISION = "2026_10_25_task_series"
NEW_TASK_COLUMNS = {"series_id", "auto_skipped_at"}
SERIES_ID_INDEX = "ix_tasks_series_id"
SERIES_DATE_INDEX = "uq_tasks_series_scheduled_date"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "task-series.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def _columns(engine, table: str = "tasks") -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(table)}


def _index_names(engine, table: str) -> set[str]:
    return {
        index["name"] for index in inspect(engine).get_indexes(table) if index["name"] is not None
    }


def _index(engine, name: str) -> dict | None:
    for index in inspect(engine).get_indexes("tasks"):
        if index["name"] == name:
            return index
    return None


def _foreign_keys(engine, table: str) -> dict[str, dict]:
    # SQLite reflection returns ``name=None`` for a constraint the migration did
    # not name explicitly, and two unnamed FKs would collapse into one dict entry
    # (whichever the inspector lists last). Key by the constrained columns then,
    # so the goal_id FK is always visible however the batch recreate ordered them.
    return {
        (fk["name"] or ",".join(fk["constrained_columns"])): fk
        for fk in inspect(engine).get_foreign_keys(table)
    }


def test_series_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {revision.revision for revision in script.walk_revisions()}
    assert SERIES_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_migration_adds_the_anchor_link_and_downgrades_cleanly(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert NEW_TASK_COLUMNS.isdisjoint(_columns(engine))
    assert "task_series" not in inspect(engine).get_table_names()

    # One historical row, written before the series anchor existed.
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO tasks "
                "(id, user_id, reference_number, title, priority, status, life_area, "
                "deferred_count, sort_rank) "
                "VALUES ('t1', 'u1', 1000, 'Old task', 3, 'confirmed', 'personal', 0, 0)"
            )
        )

    command.upgrade(config, "head")

    # The anchor table and its additive columns exist.
    assert "task_series" in inspect(engine).get_table_names()
    series_columns = _columns(engine, "task_series")
    assert {
        "user_id",
        "title",
        "description",
        "priority",
        "life_area",
        "goal_id",
        "estimated_minutes",
        "effort_level",
        "effort_category",
        "scheduled_time",
        "source",
        "freq",
        "interval",
        "dow_mask",
        "month_day",
        "until",
        "count",
        "start_date",
        "ended_at",
        "materialized_through",
        "created_at",
        "updated_at",
    } <= series_columns
    assert _columns(engine) >= NEW_TASK_COLUMNS
    assert SERIES_ID_INDEX in _index_names(engine, "tasks")
    unique_index = _index(engine, SERIES_DATE_INDEX)
    assert unique_index is not None
    assert unique_index["column_names"] == ["series_id", "scheduled_date"]
    assert unique_index["unique"] == 1
    # The anchor link and the goal link both SET NULL rather than cascade.
    task_fks = _foreign_keys(engine, "tasks")
    assert any(fk["constrained_columns"] == ["series_id"] for fk in task_fks.values())
    assert any(
        fk["constrained_columns"] == ["goal_id"]
        and fk.get("options", {}).get("ondelete") == "SET NULL"
        for fk in _foreign_keys(engine, "task_series").values()
    )

    # No backfill: the pre-existing row keeps NULL for both new columns.
    with engine.connect() as connection:
        series_id, auto_skipped_at = connection.execute(
            text("SELECT series_id, auto_skipped_at FROM tasks WHERE id = 't1'")
        ).one()
    assert (series_id, auto_skipped_at) == (None, None)

    # The unique index deliberately counts soft-deleted rows: a deleted
    # occurrence still occupies its (series, date) slot, so the materializer
    # can never silently re-create it.
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO task_series "
                "(id, user_id, title, priority, life_area, source, freq, interval, start_date, "
                "created_at, updated_at) "
                "VALUES ('s1', 'u1', 'Run', 3, 'personal', 'manual', 'daily', 1, '2026-10-25', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO tasks "
                "(id, user_id, reference_number, title, priority, status, life_area, "
                "deferred_count, sort_rank, series_id, scheduled_date, deleted_at) "
                "VALUES ('t2', 'u1', 1001, 'Run', 3, 'skipped', 'personal', 0, 0, 's1', "
                "'2026-10-25', '2026-10-26 00:00:00')"
            )
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO tasks "
                "(id, user_id, reference_number, title, priority, status, life_area, "
                "deferred_count, sort_rank, series_id, scheduled_date) "
                "VALUES ('t3', 'u1', 1002, 'Run', 3, 'scheduled', 'personal', 0, 0, 's1', "
                "'2026-10-25')"
            )
        )

    # One-off rows are unaffected: many share a NULL series id.
    with engine.begin() as connection:
        for task_id, reference in (("t4", 1003), ("t5", 1004)):
            connection.execute(
                text(
                    "INSERT INTO tasks "
                    "(id, user_id, reference_number, title, priority, status, life_area, "
                    "deferred_count, sort_rank, scheduled_date) "
                    "VALUES (:id, 'u1', :reference, 'One off', 3, 'scheduled', 'personal', 0, 0, "
                    "'2026-10-25')"
                ),
                {"id": task_id, "reference": reference},
            )

    command.downgrade(config, PARENT_REVISION)
    assert "task_series" not in inspect(engine).get_table_names()
    assert NEW_TASK_COLUMNS.isdisjoint(_columns(engine))
    assert SERIES_ID_INDEX not in _index_names(engine, "tasks")
    assert SERIES_DATE_INDEX not in _index_names(engine, "tasks")
    # Downgrade drops the two columns but leaves the task rows themselves.
    with engine.connect() as connection:
        remaining = connection.execute(text("SELECT id FROM tasks ORDER BY id")).scalars().all()
    assert remaining == ["t1", "t2", "t4", "t5"]
