"""Migration up/down for the quota cadence (#272, T1).

Mirrors ``test_task_series_migration.py``: migrate a scratch DB to the parent
revision, insert a historical series and task, migrate to head, prove the
additive columns and the target-count constraint, then downgrade to prove the
rollback is real. There is no backfill: a series created before the migration
reads as ``cadence='date_set'`` by server default and keeps working unchanged.
"""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_26_drop_journal_mining"
QUOTA_REVISION = "2026_10_27_task_quota"
COUNT_REVISION = "2026_10_28_task_quota_count"
NEW_SERIES_COLUMNS = {"cadence", "period", "target_count"}
NEW_TASK_COLUMNS = {"quota_target", "quota_count"}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "task-quota.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def _columns(engine, table: str = "tasks") -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(table)}


def _insert_series(connection, user_id: str = "u1"):
    connection.execute(
        text(
            "INSERT INTO task_series "
            "(id, user_id, title, priority, life_area, source, freq, interval, start_date, "
            "created_at, updated_at) "
            "VALUES ('s1', :user, 'Run', 3, 'personal', 'manual', 'daily', 1, '2026-10-19', "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ),
        {"user": user_id},
    )
    connection.execute(
        text(
            "INSERT INTO tasks "
            "(id, user_id, reference_number, title, priority, status, life_area, "
            "deferred_count, sort_rank) "
            "VALUES ('t1', :user, 1000, 'Old task', 3, 'confirmed', 'personal', 0, 0)"
        ),
        {"user": user_id},
    )


def test_quota_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {revision.revision for revision in script.walk_revisions()}
    assert QUOTA_REVISION in revisions
    assert COUNT_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_migration_adds_the_quota_columns_and_downgrades_cleanly(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert NEW_SERIES_COLUMNS.isdisjoint(_columns(engine, "task_series"))
    assert NEW_TASK_COLUMNS.isdisjoint(_columns(engine))

    with engine.begin() as connection:
        _insert_series(connection)

    command.upgrade(config, "head")

    assert _columns(engine, "task_series") >= NEW_SERIES_COLUMNS
    assert _columns(engine) >= NEW_TASK_COLUMNS

    # No backfill: the historical series is a date-set series and the task has
    # no quota snapshot.
    with engine.connect() as connection:
        cadence, period, target = connection.execute(
            text("SELECT cadence, period, target_count FROM task_series WHERE id = 's1'")
        ).one()
        quota_target, quota_count = connection.execute(
            text("SELECT quota_target, quota_count FROM tasks WHERE id = 't1'")
        ).one()
    assert (cadence, period, target) == ("date_set", None, None)
    assert (quota_target, quota_count) == (None, None)

    # A quota row round-trips through the new columns...
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE task_series SET cadence = 'quota', period = 'week', target_count = 3 "
                "WHERE id = 's1'"
            )
        )
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT cadence, target_count FROM task_series WHERE id = 's1'")
        ).one() == ("quota", 3)

    # ...and a non-positive target is refused by the check constraint.
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("UPDATE task_series SET target_count = 0 WHERE id = 's1'"))

    # A counted log round-trips, and a zero/negative count is refused.
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE tasks SET quota_count = 2, quota_target = 3 WHERE id = 't1'")
        )
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT quota_count, quota_target FROM tasks WHERE id = 't1'")
        ).one() == (2, 3)
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("UPDATE tasks SET quota_count = 0 WHERE id = 't1'"))

    command.downgrade(config, PARENT_REVISION)
    assert NEW_SERIES_COLUMNS.isdisjoint(_columns(engine, "task_series"))
    assert NEW_TASK_COLUMNS.isdisjoint(_columns(engine))
    # Downgrade drops the columns but leaves the rows themselves.
    with engine.connect() as connection:
        remaining = connection.execute(text("SELECT id FROM tasks")).scalars().all()
        series_remaining = connection.execute(text("SELECT id FROM task_series")).scalars().all()
    assert remaining == ["t1"]
    assert series_remaining == ["s1"]
