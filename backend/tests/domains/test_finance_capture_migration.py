"""Capture migrations: phone-only v1 tombstone and the evidence cascade (#333).

Migrates a scratch DB through the ledger parent, the capture tables and the
phone-only tombstone, then downgrades to prove both rollbacks.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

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

    upgrade_cached(config, LEDGER_REVISION)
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


GMAIL_REVISION = "2026_11_16_finance_gmail_capture"

GMAIL_CONNECTION_COLUMNS = {
    "id",
    "user_id",
    "email",
    "refresh_token_encrypted",
    "scopes",
    "status",
    "connected_at",
    "last_synced_at",
    "last_sync_error",
    "history_id",
    "history_synced_at",
    "rescan_from",
    "fetch_retries",
    "backfill_state",
    "backfill_window_start",
    "backfill_page_token",
    "backfill_imported",
    "created_at",
    "updated_at",
}


def test_gmail_capture_migration_adds_the_connection_and_evidence_columns(tmp_path):
    from sqlalchemy import text

    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PHONE_ONLY_REVISION)
    assert "finance_gmail_connections" not in set(inspect(engine).get_table_names())
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, email, password_hash, name, preferences) VALUES ('u', 'e', 'x', 'n', '{}')"
            )
        )
        for key, parsed_at in (("parsed", "2026-11-01 00:00:00"), ("raw", None)):
            conn.execute(
                text(
                    "INSERT INTO finance_source_records "
                    "(id, user_id, source, external_message_id, parsed_at) "
                    "VALUES (:id, 'u', 'gmail', :id, :parsed_at)"
                ),
                {"id": key, "parsed_at": parsed_at},
            )

    command.upgrade(config, GMAIL_REVISION)
    inspector = inspect(engine)
    assert {c["name"] for c in inspector.get_columns("finance_gmail_connections")} == (
        GMAIL_CONNECTION_COLUMNS
    )
    record_columns = {c["name"] for c in inspector.get_columns("finance_source_records")}
    assert {"dkim_domain", "parse_state", "attachments_json"} <= record_columns
    assert "uq_finance_gmail_connections_user_id" in {
        c["name"] for c in inspector.get_unique_constraints("finance_gmail_connections")
    }
    with engine.begin() as conn:
        states = dict(
            conn.execute(text("SELECT id, parse_state FROM finance_source_records")).all()
        )
    assert states == {"parsed": "extracted", "raw": "pending"}

    command.downgrade(config, PHONE_ONLY_REVISION)
    inspector = inspect(engine)
    assert "finance_gmail_connections" not in set(inspector.get_table_names())
    record_columns = {c["name"] for c in inspector.get_columns("finance_source_records")}
    assert record_columns.isdisjoint({"dkim_domain", "parse_state", "attachments_json"})
    command.upgrade(config, GMAIL_REVISION)  # and it re-applies cleanly


def test_gmail_backfill_extension_migration_adds_and_drops_the_nullable_column(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    extension_revision = "2026_11_19_gmail_backfill_extend"

    command.upgrade(config, extension_revision)
    columns = {c["name"]: c for c in inspect(engine).get_columns("finance_gmail_connections")}
    assert columns["backfill_extend_before"]["nullable"] is True

    command.downgrade(config, "2026_11_19_memory_money_value")
    columns = {c["name"] for c in inspect(engine).get_columns("finance_gmail_connections")}
    assert "backfill_extend_before" not in columns
