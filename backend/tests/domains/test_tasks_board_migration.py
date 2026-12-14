"""Migration up/down for the board columns (#219).

Mirrors ``test_item_reasons_migration.py``: migrate a scratch DB to the
parent revision, insert a historical row, migrate to head, prove the additive
schema, then downgrade to prove the rollback is real. The three columns are
nullable with no backfill, so a task that existed before the migration keeps
NULL: stable age order and the automatic zone tint.
"""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_22_journal_extraction_snapshot"
BOARD_REVISION = "2026_10_23_tasks_board_columns"
NEW_COLUMNS = {"board_rank", "note_color", "added_by"}
NEW_INDEX = "ix_tasks_user_id_board_rank"
CHECK_CONSTRAINTS = {"ck_tasks_note_color", "ck_tasks_added_by"}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "tasks-board-columns.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def _columns(engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("tasks")}


def _index(engine) -> dict | None:
    for index in inspect(engine).get_indexes("tasks"):
        if index["name"] == NEW_INDEX:
            return index
    return None


def _check_constraints(engine) -> set[str]:
    return {
        constraint["name"]
        for constraint in inspect(engine).get_check_constraints("tasks")
        if constraint["name"] is not None
    }


def test_board_columns_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {revision.revision for revision in script.walk_revisions()}
    assert BOARD_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_migration_adds_nullable_board_columns_and_downgrades_cleanly(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert NEW_COLUMNS.isdisjoint(_columns(engine))
    assert NEW_INDEX not in {index["name"] for index in inspect(engine).get_indexes("tasks")}

    # One historical row, written before the board columns existed.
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
    assert _columns(engine) >= NEW_COLUMNS
    index = _index(engine)
    assert index is not None
    assert index["column_names"] == ["user_id", "board_rank"]
    assert _check_constraints(engine) >= CHECK_CONSTRAINTS

    # No backfill: the pre-existing row keeps NULL, which means "never placed",
    # "automatic tint" and "provenance unknown".
    with engine.connect() as connection:
        board_rank, note_color, added_by = connection.execute(
            text("SELECT board_rank, note_color, added_by FROM tasks WHERE id = 't1'")
        ).one()
    assert (board_rank, note_color, added_by) == (None, None, None)

    # The check constraints are real, not just declared: only the four warm
    # tints and the two provenance values are storable.
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("UPDATE tasks SET note_color = 'red' WHERE id = 't1'"))
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("UPDATE tasks SET added_by = 'system' WHERE id = 't1'"))

    command.downgrade(config, PARENT_REVISION)
    assert NEW_COLUMNS.isdisjoint(_columns(engine))
    assert _index(engine) is None
    assert CHECK_CONSTRAINTS.isdisjoint(_check_constraints(engine))
