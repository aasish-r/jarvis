"""Migration up/down for ADR-0035: reasons on the item, no dispositions, no missed.

Migrates a scratch DB to the parent revision, inserts a stored-missed block, a
session feedback row with a missed reason and a disposition row, migrates to
head, and proves the backfill + schema changes. Then downgrades to prove the
rollback recreates the dropped shape. No app session and no network.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_23_tasks_board_columns"
REASONS_REVISION = "2026_10_24_item_reasons"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "item-reasons.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def _columns(engine, table: str) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(table)}


def _table_sql(engine, table: str) -> str:
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = :name"),
            {"name": table},
        ).scalar_one()
    return str(row)


def test_reasons_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {revision.revision for revision in script.walk_revisions()}
    assert REASONS_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_migration_backfills_missed_and_downgrades_cleanly(tmp_path):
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
        connection.execute(
            text(
                "INSERT INTO time_blocks "
                "(id, user_id, title, block_type, life_area, source, starts_at, status) "
                "VALUES ('b1', 'u1', 'Forgotten focus', 'focus', 'work', 'manual', "
                "'2026-10-19 09:00:00.000000', 'missed')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO session_feedback "
                "(id, user_id, time_block_id, missed_reason) "
                "VALUES ('f1', 'u1', 'b1', 'tired')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO coaching_dispositions "
                "(id, user_id, ref_type, ref_id, status, resolved_at, resolution_day) "
                "VALUES ('d1', 'u1', 'time_block', 'b1', 'done', "
                "'2026-10-19 08:30:00.000000', '2026-10-19')"
            )
        )

    command.upgrade(config, "head")

    # The stored miss becomes an ordinary planned block; nothing else is lost.
    with engine.connect() as connection:
        status = connection.execute(
            text("SELECT status FROM time_blocks WHERE id = 'b1'")
        ).scalar_one()
        feedback = connection.execute(
            text("SELECT note FROM session_feedback WHERE id = 'f1'")
        ).scalar_one()
    assert status == "planned"
    assert feedback is None

    # The status constraint no longer admits missed.
    time_blocks_sql = _table_sql(engine, "time_blocks")
    assert "missed" not in time_blocks_sql
    assert "cancelled" in time_blocks_sql

    # The disposition layer and the missed reason column are gone.
    assert "coaching_dispositions" not in inspect(engine).get_table_names()
    assert "missed_reason" not in _columns(engine, "session_feedback")

    command.downgrade(config, PARENT_REVISION)

    # The rollback restores the dropped shape (empty dispositions table included).
    table_names = inspect(engine).get_table_names()
    assert "coaching_dispositions" in table_names
    disposition_columns = _columns(engine, "coaching_dispositions")
    assert {"resolution_day", "destination", "reason"} <= disposition_columns
    assert "missed_reason" in _columns(engine, "session_feedback")
    assert "missed" in _table_sql(engine, "time_blocks")
    # History is not invented on the way down: the backfilled row stays planned.
    with engine.connect() as connection:
        status = connection.execute(
            text("SELECT status FROM time_blocks WHERE id = 'b1'")
        ).scalar_one()
    assert status == "planned"
