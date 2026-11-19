"""Value-links migration up/down on a scratch DB (#520)."""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command

PARENT_REVISION = "2026_11_19_finance_card_statements"
REVISION = "2026_11_19_finance_value_links"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'value.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def test_the_migration_follows_its_parent_on_a_single_line():
    # Later migrations stack on top, so assert ancestry, not "is the head".
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    heads = script.get_heads()
    assert len(heads) == 1
    assert REVISION in {rev.revision for rev in script.walk_revisions(head=heads[0])}


def test_up_creates_the_table_with_its_checks_and_down_drops_it(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    command.upgrade(config, REVISION)
    inspector = inspect(engine)
    columns = {c["name"] for c in inspector.get_columns("finance_value_links")}
    assert columns == {
        "id",
        "user_id",
        "bill_id",
        "transaction_id",
        "kind",
        "amount_minor",
        "occurred_on",
        "note",
        "derived",
        "deleted_at",
        "created_at",
        "updated_at",
    }
    checks = {c["name"] for c in inspector.get_check_constraints("finance_value_links")}
    assert {"ck_finance_value_links_kind", "ck_finance_value_links_amount"} <= checks
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO finance_value_links (id, user_id, bill_id, kind, amount_minor,"
                " occurred_on) VALUES ('l', 'u', 'b', 'bonus', 5, '2026-11-19')"
            )
        )

    command.downgrade(config, PARENT_REVISION)
    assert "finance_value_links" not in inspect(engine).get_table_names()
