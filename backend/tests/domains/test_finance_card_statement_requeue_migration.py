"""Card statements locked before #543 go back in the queue (tracker #2).

A statement locked before the unlock resolver (#543) carries no ``waiting_on``. With
no card attached it is in no bell item and no answer requeues it, so it stayed
``needs_password`` for good (80 in production). The migration requeues every locked
card statement that says nothing about what it waits on; the next pass tries it with
the owner's saved facts and writes a real ``waiting_on`` if it still does not open.
"""

import json
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_12_04_finance_salary_settings"
REVISION = "2026_12_04_requeue_pre543_card_statements"

WAITING = {"need": "fact", "field": "date_of_birth", "scope": None}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'requeue.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _insert(conn, row_id: str, status: str, waiting_on, account_id=None, note=None) -> None:
    conn.execute(
        text(
            "INSERT INTO finance_card_statements "
            "(id, user_id, source_record_id, issuer, account_id, status, waiting_on, note) "
            "VALUES (:id, 'u1', :src, 'hdfc', :account, :status, :waiting, :note)"
        ),
        {
            "id": row_id,
            "src": f"src-{row_id}",
            "account": account_id,
            "status": status,
            "waiting": waiting_on,
            "note": note,
        },
    )


def _statuses(url: str) -> dict[str, tuple[str, str | None]]:
    with create_engine(url).connect() as conn:
        rows = conn.execute(text("SELECT id, status, waiting_on FROM finance_card_statements"))
        return {row.id: (row.status, row.waiting_on) for row in rows}


def test_the_migration_is_the_single_head_on_the_salary_settings():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_locked_statements_that_wait_on_nothing_are_requeued(tmp_path):
    config, url = _config(tmp_path)
    upgrade_cached(config, PARENT_REVISION)
    with create_engine(url).begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        old_note = "Encrypted: add this card's password in Money settings."
        # Locked before #543: no card, SQL NULL waiting_on (the production shape).
        _insert(conn, "legacy", "needs_password", None, note=old_note)
        # Locked before #543 with a card and a failed typed password.
        _insert(conn, "legacy-typed", "wrong_password", None, account_id="a1")
        # Locked by a later pass that could name nothing: JSON null.
        _insert(conn, "json-null", "needs_password", "null")
        # Waiting on a fact: the bell asks for it, leave it alone.
        _insert(conn, "waits", "needs_password", json.dumps(WAITING), account_id="a1")
        # Read, or not a statement: never touched.
        _insert(conn, "read", "ok", "null", account_id="a1")
        _insert(conn, "leaflet", "not_statement", None)

    command.upgrade(config, REVISION)

    after = _statuses(url)
    assert after["legacy"][0] == "pending"
    assert after["legacy-typed"][0] == "pending"
    assert after["json-null"][0] == "pending"
    assert after["waits"] == ("needs_password", json.dumps(WAITING))
    assert after["read"][0] == "ok"
    assert after["leaflet"][0] == "not_statement"
    with create_engine(url).connect() as conn:
        note = conn.execute(
            text("SELECT note FROM finance_card_statements WHERE id = 'legacy'")
        ).scalar_one()
    # The old note pointed at a Money settings field that no longer exists.
    assert note is None

    # Downgrade is a no-op: a requeued statement is simply read again.
    command.downgrade(config, PARENT_REVISION)
    assert _statuses(url)["legacy"][0] == "pending"
