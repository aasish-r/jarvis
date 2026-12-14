"""Migration up/down for the two-kind slot contract (ADR-0050).

Migrates a scratch DB to the parent revision, inserts every old block type as a
block and as a series, migrates to head, and proves the backfill
(``task``→``focus``, ``personal``/``break``→``meeting``, ``focus``/``meeting``
unchanged). Downgrade is a no-op because the removed distinction is not
recoverable. No app session and no network.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_27_memory_enabled"
SLOT_TYPES_REVISION = "2026_10_28_slot_types"

OLD_TO_NEW = {
    "focus": "focus",
    "task": "focus",
    "meeting": "meeting",
    "personal": "meeting",
    "break": "meeting",
}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "slot-types.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def test_slot_types_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {revision.revision for revision in script.walk_revisions()}
    assert SLOT_TYPES_REVISION in revisions
    assert len(script.get_heads()) == 1


def _block_types(connection, table: str) -> dict[str, str]:
    rows = connection.execute(text(f"SELECT id, block_type FROM {table}")).all()
    return {row.id: row.block_type for row in rows}


def _seed(connection) -> None:
    connection.execute(
        text(
            "INSERT INTO users (id, email, password_hash, name, preferences) "
            "VALUES ('u1', 'u1@example.com', 'x', 'U', '{}')"
        )
    )
    for block_type in OLD_TO_NEW:
        connection.execute(
            text(
                "INSERT INTO time_blocks "
                "(id, user_id, title, block_type, life_area, source, starts_at, status) "
                "VALUES (:id, 'u1', :title, :block_type, 'personal', 'manual', "
                "'2026-10-28 09:00:00.000000', 'planned')"
            ),
            {"id": f"block-{block_type}", "title": block_type, "block_type": block_type},
        )
        connection.execute(
            text(
                "INSERT INTO slot_series "
                "(id, user_id, title, block_type, freq, start_date, start_time, "
                "duration_minutes) "
                "VALUES (:id, 'u1', :title, :block_type, 'daily', '2026-10-28', "
                "'09:00:00.000000', 60)"
            ),
            {"id": f"series-{block_type}", "title": block_type, "block_type": block_type},
        )


def test_migration_backfills_slot_types_and_downgrades_as_a_noop(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    with engine.begin() as connection:
        _seed(connection)

    command.upgrade(config, "head")

    with engine.begin() as connection:
        for table, prefix in (("time_blocks", "block"), ("slot_series", "series")):
            stored = _block_types(connection, table)
            assert {old: stored[f"{prefix}-{old}"] for old in OLD_TO_NEW} == OLD_TO_NEW, table

    # The removed distinctions cannot be restored, so downgrade keeps the
    # surviving values instead of guessing.
    command.downgrade(config, PARENT_REVISION)
    with engine.begin() as connection:
        stored = _block_types(connection, "time_blocks")
    assert set(stored.values()) <= {"focus", "meeting"}
