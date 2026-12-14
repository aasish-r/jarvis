"""Answered pending actions keep their resolution (#549 review)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_28_journal_notes_and_threads"
REVISION = "2026_11_28_pending_action_resolution"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'pending_resolution.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _columns(url: str) -> set[str]:
    return {c["name"] for c in inspect(create_engine(url)).get_columns("pending_actions")}


def _pending(conn, pending_id: str) -> None:
    conn.execute(
        text(
            "INSERT INTO pending_actions (id, user_id, capability_name, params, summary, "
            "items, expires_at, created_at) VALUES (:id, 'u1', 'tasks.delete', '{}', 's', "
            "'[]', '2999-01-01 00:00:00', CURRENT_TIMESTAMP)"
        ),
        {"id": pending_id},
    )


def test_the_migration_follows_journal_notes_with_one_head():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_upgrade_adds_resolution_and_downgrade_drops_answered_rows(tmp_path):
    config, url = _config(tmp_path)
    upgrade_cached(config, PARENT_REVISION)
    with create_engine(url).begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, email, password_hash, name, preferences) "
                "VALUES ('u1', 'a@example.com', 'x', 'A', '{}')"
            )
        )
        _pending(conn, "open-before")

    command.upgrade(config, REVISION)

    assert "resolution" in _columns(url)
    with create_engine(url).begin() as conn:
        # A row staged before the upgrade is still open.
        assert (
            conn.execute(
                text("SELECT resolution FROM pending_actions WHERE id = 'open-before'")
            ).scalar()
            is None
        )
        _pending(conn, "approved")
        _pending(conn, "rejected")
        conn.execute(
            text("UPDATE pending_actions SET resolution = 'approved' WHERE id = 'approved'")
        )
        conn.execute(
            text("UPDATE pending_actions SET resolution = 'rejected' WHERE id = 'rejected'")
        )

    command.downgrade(config, PARENT_REVISION)

    assert "resolution" not in _columns(url)
    with create_engine(url).connect() as conn:
        # Old code reads any unexpired row as open: answered rows must not survive.
        ids = {row[0] for row in conn.execute(text("SELECT id FROM pending_actions"))}
        assert ids == {"open-before"}
