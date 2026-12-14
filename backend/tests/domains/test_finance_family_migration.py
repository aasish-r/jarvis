"""Family-money migration up/down on a scratch DB, on the single head."""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_16_finance_account_archived_at"
REVISION = "2026_11_16_finance_family"


def _config(tmp_path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'family.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _insert_row(conn, row_id: str, direction: str, flow: str | None) -> None:
    conn.execute(
        text(
            "INSERT INTO finance_transactions (id, user_id, occurred_on, amount_minor, "
            "my_share_minor, direction, flow) VALUES (:id, 'u1', '2026-11-01', 500, 500, "
            ":direction, :flow)"
        ),
        {"id": row_id, "direction": direction, "flow": flow},
    )


def test_family_migration_up_and_down(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    columns = {c["name"] for c in inspect(engine).get_columns("finance_transactions")}
    assert "flow" not in columns

    command.upgrade(config, REVISION)
    columns = {c["name"] for c in inspect(engine).get_columns("finance_transactions")}
    assert "flow" in columns
    index = next(
        i
        for i in inspect(engine).get_indexes("finance_transactions")
        if i["name"] == "uq_finance_transactions_user_source_ref"
    )
    assert index["unique"]
    with engine.begin() as conn:
        _insert_row(conn, "sent", "family", "out")
        _insert_row(conn, "received", "family", "in")
        conn.execute(
            text(
                "INSERT INTO finance_payee_rules (id, user_id, match_key, label, direction) "
                "VALUES ('r1', 'u1', 'amma', 'Amma', 'family')"
            )
        )
    for direction, flow in (("family", "sideways"), ("family", None), ("expense", "out")):
        with pytest.raises(IntegrityError), engine.begin() as conn:
            _insert_row(conn, "bad", direction, flow)

    command.downgrade(config, PARENT_REVISION)
    with engine.connect() as conn:
        directions = dict(
            conn.execute(text("SELECT id, direction FROM finance_transactions")).all()
        )
        rule = conn.execute(text("SELECT direction FROM finance_payee_rules")).scalar_one()
    assert directions == {"sent": "expense", "received": "income"}
    assert rule is None
    columns = {c["name"] for c in inspect(engine).get_columns("finance_transactions")}
    assert "flow" not in columns


def test_family_migration_is_the_single_head(tmp_path):
    config, _ = _config(tmp_path)
    script = ScriptDirectory.from_config(config)
    # Later migrations stack on it; the point is one linear history that has it.
    assert len(script.get_heads()) == 1
    assert REVISION in {revision.revision for revision in script.walk_revisions()}
