"""Migration up/down for journal extraction receipts (#308, T8).

Same shape as the sibling journal migration tests: migrate a scratch DB to the
parent, prove the additive table, then downgrade to prove the rollback is real.
The single-head assertion guards against a second alembic head landing beside
this one (another ticket can add a migration on main while this branch lives).
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_27_memory_enabled"
RECEIPTS_REVISION = "2026_10_28_journal_extraction_receipts"
TABLE = "extraction_receipts"
INDEX = "ix_extraction_receipts_user_source"
COLUMNS = {
    "id",
    "user_id",
    "source",
    "input_source_id",
    "items",
    "suggestion_count",
    "undone_at",
    "created_at",
    "updated_at",
}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "journal-extraction-receipts.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def _tables(engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def test_receipts_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {revision.revision for revision in script.walk_revisions()}
    assert RECEIPTS_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_migration_creates_the_owned_receipt_table_and_downgrades_cleanly(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert TABLE not in _tables(engine)

    command.upgrade(config, "head")
    assert TABLE in _tables(engine)
    inspector = inspect(engine)
    assert {column["name"] for column in inspector.get_columns(TABLE)} == COLUMNS
    assert {index["name"] for index in inspector.get_indexes(TABLE)} == {INDEX}
    undone_at = next(
        column for column in inspector.get_columns(TABLE) if column["name"] == "undone_at"
    )
    assert undone_at["nullable"] is True

    # An active receipt round-trips the JSON items + server defaults.
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO extraction_receipts "
                "(id, user_id, source, input_source_id, items, suggestion_count, "
                "created_at, updated_at) "
                "VALUES ('r1', 'u1', 'journal', 'i1', "
                '\'[{"entity_type": "task", "entity_id": "t1", "label": "Call amma"}]\', '
                "1, '2026-10-28 09:00:00.000000', '2026-10-28 09:00:00.000000')"
            )
        )
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT source, suggestion_count, undone_at FROM extraction_receipts "
                "WHERE id = 'r1'"
            )
        ).one()
    assert tuple(row) == ("journal", 1, None)

    command.downgrade(config, PARENT_REVISION)
    assert TABLE not in _tables(engine)
