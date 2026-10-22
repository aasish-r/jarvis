"""Migration up/down for day-scoped dispositions (#207).

Mirrors ``test_gcal_busy_migration.py``: migrate a scratch DB to the parent
revision, insert a historical row, migrate to head, prove the backfill and the
additive schema, then downgrade to prove the rollback is real. No app session
and no network.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from alembic import command

PARENT_REVISION = "2026_10_21_drop_coaching_commitments"
DISPOSITION_REVISION = "2026_10_22_disposition_resolution_day"
NEW_COLUMNS = {"resolution_day", "destination"}
NEW_INDEX = "ix_coaching_dispositions_user_resolution_day"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "disposition-resolution-day.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def _columns(engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("coaching_dispositions")}


def test_disposition_resolution_day_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {revision.revision for revision in script.walk_revisions()}
    assert DISPOSITION_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_migration_backfills_the_resolution_day_and_downgrades_cleanly(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    command.upgrade(config, PARENT_REVISION)
    assert NEW_COLUMNS.isdisjoint(_columns(engine))

    # One historical row, written before the columns existed.
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO coaching_dispositions "
                "(id, user_id, ref_type, ref_id, status, resolved_at, created_at) "
                "VALUES ('d1', 'u1', 'task', 't1', 'done', "
                "'2026-10-19 08:30:00.000000', '2026-10-19 08:30:00.000000')"
            )
        )

    command.upgrade(config, "head")
    assert _columns(engine) >= NEW_COLUMNS
    indexes = {index["name"] for index in inspect(engine).get_indexes("coaching_dispositions")}
    assert NEW_INDEX in indexes
    with engine.connect() as connection:
        resolution_day = connection.execute(
            text("SELECT resolution_day FROM coaching_dispositions WHERE id = 'd1'")
        ).scalar_one()
        destination = connection.execute(
            text("SELECT destination FROM coaching_dispositions WHERE id = 'd1'")
        ).scalar_one()
    assert str(resolution_day)[:10] == "2026-10-19"
    assert destination is None

    command.downgrade(config, PARENT_REVISION)
    assert NEW_COLUMNS.isdisjoint(_columns(engine))
    indexes = {index["name"] for index in inspect(engine).get_indexes("coaching_dispositions")}
    assert NEW_INDEX not in indexes
