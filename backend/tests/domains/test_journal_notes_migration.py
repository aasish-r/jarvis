"""Journal notes, hidden journal threads and prompt sources (#549 T1, ADR-0059)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_23_widen_card_statement_issuer"
REVISION = "2026_11_28_journal_notes_and_threads"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'journal_notes.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _columns(url: str, table: str) -> set[str]:
    return {c["name"] for c in inspect(create_engine(url)).get_columns(table)}


def _index_sql(url: str, name: str) -> str | None:
    with create_engine(url).connect() as conn:
        return conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = :n"), {"n": name}
        ).scalar()


def _seed(url: str) -> None:
    with create_engine(url).begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, email, password_hash, name, preferences) "
                "VALUES ('u1', 'a@example.com', 'x', 'A', '{}')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO coaching_digest_items "
                "(id, user_id, day, kind, ref_type, ref_id, statement, question, status) "
                "VALUES ('d1', 'u1', '2026-11-27', 'task_stale', 'task', 't1', 's', 'q', 'pending')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO conversations (id, user_id, status, created_at, updated_at) "
                "VALUES ('c1', 'u1', 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )


def test_the_migration_follows_the_issuer_width_with_one_head():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_upgrade_adds_notes_threads_and_sources_and_downgrade_removes_them(tmp_path):
    config, url = _config(tmp_path)
    upgrade_cached(config, PARENT_REVISION)
    active_index = _index_sql(url, "uq_conversations_active_user")
    assert active_index is not None and "status = 'active'" in active_index
    _seed(url)

    command.upgrade(config, REVISION)

    assert "journal_notes" in inspect(create_engine(url)).get_table_names()
    assert {
        "entry_date",
        "input_source_id",
        "source_line",
        "state",
        "label",
        "ref_type",
        "ref_id",
        "assistant_action_id",
        "pending_action_id",
        "choices",
        "chosen_choice_id",
    } <= _columns(url, "journal_notes")
    assert "journal_day" in _columns(url, "conversations")
    assert _index_sql(url, "uq_conversations_active_user") == active_index
    assert "journal_day IS NOT NULL" in (_index_sql(url, "uq_conversations_journal_day") or "")
    with create_engine(url).begin() as conn:
        # The existing coach row keeps working and reads as a coach prompt.
        assert conn.execute(text("SELECT source FROM coaching_digest_items")).scalar() == "coach"
        # A hidden journal thread sits beside the active Conversation.
        conn.execute(
            text(
                "INSERT INTO conversations (id, user_id, status, journal_day, created_at, "
                "updated_at) VALUES ('j1', 'u1', 'journal', '2026-11-28', CURRENT_TIMESTAMP, "
                "CURRENT_TIMESTAMP)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO coaching_digest_items (id, user_id, day, kind, ref_type, ref_id, "
                "statement, question, status, source) VALUES ('d2', 'u1', '2026-11-28', "
                "'journal_question', 'journal', 'k1', '', 'Why?', 'retired', 'journal')"
            )
        )
        conn.execute(text("UPDATE coaching_digest_items SET status = 'accepted' WHERE id = 'd1'"))

    command.downgrade(config, PARENT_REVISION)

    assert "journal_notes" not in inspect(create_engine(url)).get_table_names()
    assert "journal_day" not in _columns(url, "conversations")
    assert "source" not in _columns(url, "coaching_digest_items")
    assert _index_sql(url, "uq_conversations_active_user") == active_index
    with create_engine(url).connect() as conn:
        rows = conn.execute(text("SELECT id, status FROM coaching_digest_items")).all()
        assert rows == [("d1", "answered")]
        threads = dict(conn.execute(text("SELECT id, status FROM conversations")).all())
        assert threads == {"c1": "active", "j1": "archived"}
