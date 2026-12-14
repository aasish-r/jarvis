"""Email-extraction migration up/down on a scratch DB (#354).

Seeds an evidence row and a candidate in the previous shape, upgrades, asserts the
additive source-record columns and the widened candidate kind, then downgrades
(an investment candidate maps back to ``unknown`` so the rollback cannot fail).
"""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_16_finance_richer_ledger"
REVISION = "2026_11_16_finance_email_extraction"
SOURCE_COLUMNS = {"kind", "summary", "extraction_model", "extraction_encrypted", "parse_attempts"}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'finance_t4.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def test_email_extraction_migration_is_on_the_single_linear_chain():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    heads = script.get_heads()
    assert len(heads) == 1
    chain = {rev.revision for rev in script.walk_revisions(base="base", head=heads[0])}
    assert REVISION in chain


def test_email_extraction_migration_up_and_down(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    upgrade_cached(config, PARENT_REVISION)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO finance_source_records (id, user_id, source, external_message_id, "
                "parse_state) VALUES ('s1', 'u1', 'gmail', 'm1', 'pending'), "
                "('s2', 'u1', 'gmail', 'm2', 'pending')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO finance_capture_candidates (id, user_id, source, source_record_id, "
                "status, kind, trusted) VALUES ('c1', 'u1', 'gmail', 's1', 'staged', 'expense', 1)"
            )
        )

    command.upgrade(config, REVISION)
    columns = {c["name"] for c in inspect(engine).get_columns("finance_source_records")}
    assert columns >= SOURCE_COLUMNS
    with engine.begin() as conn:
        assert conn.execute(
            text("SELECT parse_attempts, kind FROM finance_source_records WHERE id = 's1'")
        ).one() == (0, None)
        conn.execute(
            text(
                "INSERT INTO finance_capture_candidates (id, user_id, source, source_record_id, "
                "status, kind, trusted) "
                "VALUES ('c2', 'u1', 'gmail', 's2', 'staged', 'investment', 1)"
            )
        )
        conn.execute(
            text(
                "UPDATE finance_capture_candidates SET review_reasons = '[\"new_account\"]' "
                "WHERE id = 'c2'"
            )
        )
        conn.execute(
            text("UPDATE finance_source_records SET parse_state = 'processing' WHERE id = 's2'")
        )
    candidate_columns = {
        c["name"] for c in inspect(engine).get_columns("finance_capture_candidates")
    }
    assert "review_reasons" in candidate_columns
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text("UPDATE finance_capture_candidates SET kind = 'bogus' WHERE id = 'c1'"))
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text("UPDATE finance_source_records SET parse_state = 'bogus'"))

    command.downgrade(config, PARENT_REVISION)
    columns = {c["name"] for c in inspect(engine).get_columns("finance_source_records")}
    assert SOURCE_COLUMNS.isdisjoint(columns)
    with engine.connect() as conn:
        kinds = dict(conn.execute(text("SELECT id, kind FROM finance_capture_candidates")).all())
        states = dict(
            conn.execute(text("SELECT id, parse_state FROM finance_source_records")).all()
        )
    assert kinds == {"c1": "expense", "c2": "unknown"}
    assert states == {"s1": "pending", "s2": "pending"}  # a claim returns to the queue
    candidate_columns = {
        c["name"] for c in inspect(engine).get_columns("finance_capture_candidates")
    }
    assert "review_reasons" not in candidate_columns
