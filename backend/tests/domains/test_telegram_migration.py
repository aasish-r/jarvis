from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

# The revision this migration drops the Telegram tables from.
TELEGRAM_TABLES = {
    "telegram_link_tokens",
    "task_outbound_messages",
    "pending_telegram_actions",
}
PARENT_REVISION = "2026_10_03_message_attachments"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "telegram-drop.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config, f"sqlite:///{database_path}"


def test_telegram_drop_migration_is_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1


def test_telegram_drop_migration_removes_and_restores_tables(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    # Before the migration all three Telegram tables exist.
    upgrade_cached(config, PARENT_REVISION)
    assert set(inspect(engine).get_table_names()) >= TELEGRAM_TABLES

    # Upgrading to head drops them...
    command.upgrade(config, "head")
    tables_after_upgrade = set(inspect(engine).get_table_names())
    assert TELEGRAM_TABLES.isdisjoint(tables_after_upgrade)
    # ...but the shared extraction table the journal depends on survives.
    assert "input_sources" in tables_after_upgrade
    assert "telegram_chat_id" not in {
        c["name"] for c in inspect(engine).get_columns("user_settings")
    }

    # Downgrading recreates the Telegram schema.
    command.downgrade(config, PARENT_REVISION)
    tables_after_downgrade = set(inspect(engine).get_table_names())
    assert tables_after_downgrade >= TELEGRAM_TABLES
    assert "input_sources" in tables_after_downgrade

    inspector = inspect(engine)
    assert "chat_id" in {c["name"] for c in inspector.get_columns("task_outbound_messages")}
    assert "telegram_message_id" in {
        c["name"] for c in inspector.get_columns("pending_telegram_actions")
    }
    assert "token" in {c["name"] for c in inspector.get_columns("telegram_link_tokens")}
    assert "telegram_chat_id" in {c["name"] for c in inspector.get_columns("user_settings")}
