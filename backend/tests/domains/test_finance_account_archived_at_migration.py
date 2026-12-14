"""``finance_accounts.archived_at`` migration up/down on a scratch DB (#354)."""

from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_16_finance_wallet_accounts"
REVISION = "2026_11_16_finance_account_archived_at"


def _columns(engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("finance_accounts")}


def test_archived_at_migration_up_and_down(tmp_path):
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'archived.db'}"
    config.set_main_option("sqlalchemy.url", url)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert "archived_at" not in _columns(engine)
    command.upgrade(config, REVISION)
    assert "archived_at" in _columns(engine)
    command.downgrade(config, PARENT_REVISION)
    assert "archived_at" not in _columns(engine)
