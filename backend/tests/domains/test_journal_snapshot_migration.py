"""Migration up/down for the journal extraction snapshot (#212).

Mirrors ``test_item_reasons_migration.py``: migrate a scratch DB to the
parent revision, insert a historical row, migrate to head, prove the additive
schema (snapshot column + the one-journal-row-per-user/type/date partial unique
index), then downgrade to prove the rollback is real. No app session and no
network.
"""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_22_disposition_resolution_day"
SNAPSHOT_REVISION = "2026_10_22_journal_extraction_snapshot"
NEW_COLUMN = "extracted_content"
NEW_INDEX = "uq_input_sources_user_type_date"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "journal-extraction-snapshot.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def _columns(engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("input_sources")}


def _indexes(engine) -> set[str]:
    return {index["name"] for index in inspect(engine).get_indexes("input_sources")}


def test_journal_extraction_snapshot_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {revision.revision for revision in script.walk_revisions()}
    assert SNAPSHOT_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_migration_adds_the_snapshot_column_and_unique_index_and_downgrades_cleanly(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert NEW_COLUMN not in _columns(engine)
    assert NEW_INDEX not in _indexes(engine)

    # One historical row, written before the snapshot column existed.
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO input_sources "
                "(id, user_id, type, content, date, extraction_status, "
                "received_at, created_at, updated_at) "
                "VALUES ('i1', 'u1', 'journal', 'Just a quiet day.', '2026-10-19', "
                "'extracted', '2026-10-19 08:30:00.000000', "
                "'2026-10-19 08:30:00.000000', '2026-10-19 08:30:00.000000')"
            )
        )

    command.upgrade(config, "head")
    assert NEW_COLUMN in _columns(engine)
    assert NEW_INDEX in _indexes(engine)
    with engine.connect() as connection:
        extracted_content = connection.execute(
            text("SELECT extracted_content FROM input_sources WHERE id = 'i1'")
        ).scalar_one()
    assert extracted_content is None

    # The unique guarantee is partial to journal rows: another input-source
    # type (fitness capture, generic inputs) may still hold several rows per
    # day, while a second journal row for the same day is rejected.
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO input_sources "
                "(id, user_id, type, content, date, extraction_status, "
                "received_at, created_at, updated_at) "
                "VALUES ('i2', 'u1', 'fitness_page', 'Capture one.', '2026-10-19', "
                "'pending', '2026-10-19 09:30:00.000000', "
                "'2026-10-19 09:30:00.000000', '2026-10-19 09:30:00.000000')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO input_sources "
                "(id, user_id, type, content, date, extraction_status, "
                "received_at, created_at, updated_at) "
                "VALUES ('i3', 'u1', 'fitness_page', 'Capture two.', '2026-10-19', "
                "'pending', '2026-10-19 10:30:00.000000', "
                "'2026-10-19 10:30:00.000000', '2026-10-19 10:30:00.000000')"
            )
        )
    with pytest.raises(Exception, match="UNIQUE"), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO input_sources "
                "(id, user_id, type, content, date, extraction_status, "
                "received_at, created_at, updated_at) "
                "VALUES ('i4', 'u1', 'journal', 'A second entry.', '2026-10-19', "
                "'pending', '2026-10-19 11:30:00.000000', "
                "'2026-10-19 11:30:00.000000', '2026-10-19 11:30:00.000000')"
            )
        )

    command.downgrade(config, PARENT_REVISION)
    assert NEW_COLUMN not in _columns(engine)
    assert NEW_INDEX not in _indexes(engine)
