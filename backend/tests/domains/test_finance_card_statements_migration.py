"""Card-statements migration up/down on a scratch DB (#528)."""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_19_finance_bills_yearly"
REVISION = "2026_11_19_finance_card_statements"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'cards.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def test_the_migration_chains_onto_the_bills_revision():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_up_adds_the_columns_and_table_and_down_reverses(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    upgrade_cached(config, PARENT_REVISION)
    command.upgrade(config, REVISION)

    inspector = inspect(engine)
    assert "statement_identity_encrypted" in {
        c["name"] for c in inspector.get_columns("finance_settings")
    }
    assert {"statement_pattern_id", "statement_password_encrypted"} <= {
        c["name"] for c in inspector.get_columns("finance_accounts")
    }
    columns = {c["name"] for c in inspector.get_columns("finance_card_statements")}
    assert {"account_id", "period_end", "total_due_minor", "reward_points", "lines_json"} <= columns
    # No place for a PDF, its text, or any password on the statement row.
    assert not {"pdf", "text", "body", "password", "pattern_id"} & columns

    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO finance_card_statements (id, user_id, source_record_id, issuer, status)"
                " VALUES ('s', 'u', 'r', 'hdfc', 'bogus')"
            )
        )

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    assert "finance_card_statements" not in inspector.get_table_names()
    assert "statement_identity_encrypted" not in {
        c["name"] for c in inspector.get_columns("finance_settings")
    }
    assert not {"statement_pattern_id", "statement_password_encrypted"} & {
        c["name"] for c in inspector.get_columns("finance_accounts")
    }
