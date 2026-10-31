"""Capture migrations: phone-only v1 tombstone and the evidence cascade (#333).

Migrates a scratch DB through the ledger parent, the capture tables and the
phone-only tombstone, then downgrades to prove both rollbacks.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command

LEDGER_REVISION = "2026_10_30_finance_ledger"
CAPTURE_REVISION = "2026_10_31_finance_capture"
PHONE_ONLY_REVISION = "2026_10_31_finance_phone_only"

TABLES = {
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


def test_capture_migrations_are_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {rev.revision for rev in script.walk_revisions()}
    assert CAPTURE_REVISION in revisions
    assert PHONE_ONLY_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_phone_only_tombstone_drops_the_mail_connection_table(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    command.upgrade(config, LEDGER_REVISION)
    assert set(TABLES).isdisjoint(set(inspect(engine).get_table_names()))

    command.upgrade(config, CAPTURE_REVISION)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert set(TABLES) <= tables
    assert "finance_mail_connections" in tables
    for table, expected_columns in TABLES.items():
        columns = {column["name"] for column in inspector.get_columns(table)}
        assert columns >= expected_columns, table

    capture_fks = inspector.get_foreign_keys("finance_capture_candidates")
    source_record_fk = next(
        fk for fk in capture_fks if fk["referred_table"] == "finance_source_records"
    )
    assert source_record_fk["options"].get("ondelete") == "CASCADE"
    assert "uq_finance_source_records_identity" in {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("finance_source_records")
    }
    assert "uq_finance_capture_candidates_source_record" in {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("finance_capture_candidates")
    }

    # Head is the phone-only tombstone: the mail table goes, everything the
    # phone uses stays.
    command.upgrade(config, "head")
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert "finance_mail_connections" not in tables
    assert set(TABLES) <= tables
    assert "finance_transactions" in tables

    # Rolling the tombstone back recreates the exact original table.
    command.downgrade(config, CAPTURE_REVISION)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert "finance_mail_connections" in tables
    assert {column["name"] for column in inspector.get_columns("finance_mail_connections")} == {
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
    }

    # And the capture migration still rolls back to the ledger cleanly.
    command.downgrade(config, LEDGER_REVISION)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert set(TABLES).isdisjoint(tables)
    assert "finance_mail_connections" not in tables
    assert "finance_transactions" in tables
