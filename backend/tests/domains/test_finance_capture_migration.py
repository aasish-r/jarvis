"""Gmail capture migration up/down (#330).

Migrates a scratch DB to the ledger parent, then to head, asserts the capture
tables/columns and the evidence cascade, and downgrades to prove rollback.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command

PARENT_REVISION = "2026_10_30_finance_ledger"
CAPTURE_REVISION = "2026_10_31_finance_capture"

TABLES = {
    "finance_mail_connections": {
        "id",
        "user_id",
        "email",
        "refresh_token_encrypted",
        "scopes",
        "label",
        "status",
        "connected_at",
        "last_synced_at",
        "last_sync_error",
        "created_at",
        "updated_at",
    },
    "finance_import_cursors": {
        "id",
        "user_id",
        "source",
        "watermark",
        "last_synced_at",
        "last_attempt_at",
        "last_error",
        "created_at",
        "updated_at",
    },
    "finance_source_records": {
        "id",
        "user_id",
        "source",
        "external_message_id",
        "sender",
        "subject",
        "received_at",
        "raw_body_encrypted",
        "parser_version",
        "parse_note",
        "parsed_at",
        "created_at",
        "updated_at",
    },
    "finance_capture_candidates": {
        "id",
        "user_id",
        "source",
        "source_record_id",
        "status",
        "kind",
        "trusted",
        "amount_minor",
        "direction",
        "merchant",
        "occurred_on",
        "account_last4",
        "account_id",
        "reference_id",
        "parser_version",
        "suggested_head_id",
        "transaction_id",
        "note",
        "reviewed_at",
        "ignored_at",
        "created_at",
        "updated_at",
    },
}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "finance_capture.db"
    url = f"sqlite:///{database_path}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def test_capture_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {rev.revision for rev in script.walk_revisions()}
    assert CAPTURE_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_capture_migration_creates_and_drops_the_capture_tables(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    inspector = inspect(engine)

    command.upgrade(config, PARENT_REVISION)
    assert set(TABLES).isdisjoint(set(inspector.get_table_names()))

    command.upgrade(config, "head")
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert set(TABLES) <= tables

    for table, expected_columns in TABLES.items():
        columns = {column["name"] for column in inspector.get_columns(table)}
        assert columns >= expected_columns, table

    source_record_fks = inspector.get_foreign_keys("finance_capture_candidates")
    source_record_fk = next(
        fk for fk in source_record_fks if fk["referred_table"] == "finance_source_records"
    )
    assert source_record_fk["options"].get("ondelete") == "CASCADE"

    unique_indexes = {
        index["name"] for index in inspector.get_indexes("finance_source_records")
    } | {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("finance_source_records")
    }
    assert "uq_finance_source_records_identity" in unique_indexes
    assert "uq_finance_capture_candidates_source_record" in {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("finance_capture_candidates")
    }

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert set(TABLES).isdisjoint(tables)
    # The ledger from the parent migration survives the capture rollback.
    assert "finance_transactions" in tables
    assert "finance_mail_connections" not in tables
