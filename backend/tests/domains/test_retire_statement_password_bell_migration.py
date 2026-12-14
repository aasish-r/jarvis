"""Retired ``finance_statement_password`` bell rows are dismissed by migration (#543 W1fix)."""

import json
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_23_private_facts_and_statement_formats"
REVISION = "2026_11_23_retire_statement_password_bell"
RETIRED = "finance_statement_password"  # pragma: allowlist secret


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'retire_bell.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _suggestion(conn, row_id: str, kind: str, status: str, data: dict) -> None:
    conn.execute(
        text(
            "INSERT INTO suggestions (id, user_id, type, body_text, parsed_data, status)"
            " VALUES (:id, 'u1', :type, 'body', :data, :status)"
        ),
        {"id": row_id, "type": kind, "data": json.dumps(data), "status": status},
    )


def test_the_migration_sits_on_the_private_facts_migration():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_pending_retired_rows_are_dismissed_by_the_system_and_nothing_else_moves(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    upgrade_cached(config, PARENT_REVISION)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, email, password_hash, name, preferences)"
                " VALUES ('u1', 'u1@example.com', 'x', 'n', '{}')"
            )
        )
        _suggestion(conn, "old-pending", RETIRED, "pending", {"account_id": "a1"})
        _suggestion(conn, "old-done", RETIRED, "dismissed", {"account_id": "a2"})
        _suggestion(conn, "unlock", "statement_unlock", "pending", {"need": "fact"})

    command.upgrade(config, REVISION)
    with engine.connect() as conn:
        rows = {
            row.id: row
            for row in conn.execute(
                text("SELECT id, status, parsed_data, resolved_at FROM suggestions")
            )
        }
    pending = rows["old-pending"]
    assert pending.status == "dismissed"
    assert pending.resolved_at is not None
    assert json.loads(pending.parsed_data) == {"account_id": "a1", "resolved_by": "system"}
    assert rows["old-done"].status == "dismissed"
    assert json.loads(rows["old-done"].parsed_data) == {"account_id": "a2"}
    assert rows["unlock"].status == "pending"

    # The downgrade is a no-op: the rows stay dismissed.
    command.downgrade(config, PARENT_REVISION)
    with engine.connect() as conn:
        status = conn.execute(
            text("SELECT status FROM suggestions WHERE id = 'old-pending'")
        ).scalar_one()
    assert status == "dismissed"
