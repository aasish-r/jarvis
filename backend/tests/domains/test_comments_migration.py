"""Migration up/down for comments on a task OR a note.

Same shape as the sibling domain migration tests: migrate a scratch DB to the
parent revision, prove the added ``note_id`` parent / nullable ``task_id`` / XOR
check constraint, then downgrade to prove the rollback is real (task comments
survive, note comments and their attachments are removed). The single-head
assertion guards against a second alembic head landing beside this one.
"""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_28_task_quota_count"
MIGRATION_REVISION = "2026_10_30_comments_note_parent"
TABLE = "task_comments"
CHECK = "ck_task_comments_exactly_one_parent"
NOTE_FK = "fk_task_comments_note_id_notes"


def _backend_dir() -> Path:
    return Path(__file__).parents[2]


def _config(tmp_path: Path) -> tuple[Config, str]:
    config = Config(str(_backend_dir() / "alembic.ini"))
    database_path = tmp_path / "comments-note-parent.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def test_comments_parent_migration_is_on_the_single_head():
    script = ScriptDirectory.from_config(Config(str(_backend_dir() / "alembic.ini")))
    assert MIGRATION_REVISION in {revision.revision for revision in script.walk_revisions()}
    assert len(script.get_heads()) == 1


def test_migration_adds_the_note_parent_and_downgrades_cleanly(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    before = {column["name"] for column in inspect(engine).get_columns(TABLE)}
    assert "note_id" not in before

    command.upgrade(config, "head")
    inspector = inspect(engine)
    columns = {column["name"]: column for column in inspector.get_columns(TABLE)}
    assert columns["note_id"]["nullable"] is True
    assert columns["task_id"]["nullable"] is True
    assert "ix_task_comments_note_id" in {index["name"] for index in inspector.get_indexes(TABLE)}
    checks = inspector.get_check_constraints(TABLE)
    assert any(constraint["name"] == CHECK for constraint in checks)
    note_fk = next(fk for fk in inspector.get_foreign_keys(TABLE) if fk["name"] == NOTE_FK)
    assert note_fk["referred_table"] == "notes"
    assert note_fk["options"]["ondelete"] == "CASCADE"

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO task_comments (id, user_id, task_id, body, source) "
                "VALUES ('c-task', 'u1', 't1', 'task comment', 'web')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO task_comments (id, user_id, note_id, body, source) "
                "VALUES ('c-note', 'u1', 'n1', 'note comment', 'web')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO comment_attachments "
                "(id, comment_id, user_id, gcs_object, mime_type, uploaded) "
                "VALUES ('a-note', 'c-note', 'u1', 'users/u1/comments/a-note/x.jpg', "
                "'image/jpeg', 1)"
            )
        )

    # The XOR check rejects a comment with no parent or with two.
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO task_comments (id, user_id, body, source) "
                "VALUES ('c-orphan', 'u1', 'orphan', 'web')"
            )
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO task_comments (id, user_id, task_id, note_id, body, source) "
                "VALUES ('c-both', 'u1', 't1', 'n1', 'both', 'web')"
            )
        )

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    reverted = {column["name"]: column for column in inspector.get_columns(TABLE)}
    assert "note_id" not in reverted
    assert reverted["task_id"]["nullable"] is False
    with engine.connect() as connection:
        comments = connection.execute(text("SELECT id FROM task_comments ORDER BY id")).scalars()
        attachments = connection.execute(text("SELECT id FROM comment_attachments")).scalars()
    # Task comments survive the revert; note comments and their rows do not.
    assert list(comments) == ["c-task"]
    assert list(attachments) == []
