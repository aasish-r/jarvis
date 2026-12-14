"""Wallet-account migration up/down on a scratch DB (#354, FASTag)."""

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_16_finance_places_trips"
REVISION = "2026_11_16_finance_wallet_accounts"

_INSERT = (
    "INSERT INTO finance_accounts (id, user_id, name, kind, balance_minor, currency, "
    "is_archived, discovered, created_at, updated_at) VALUES "
    "(:id, 'u1', 'ICICI FASTag', 'wallet', 0, 'INR', 0, 1, '2026-11-16', '2026-11-16')"
)


def test_wallet_migration_up_and_down(tmp_path):
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'wallet.db'}"
    config.set_main_option("sqlalchemy.url", url)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text(_INSERT), {"id": "a0"})

    command.upgrade(config, REVISION)
    with engine.begin() as conn:
        conn.execute(text(_INSERT), {"id": "a1"})

    command.downgrade(config, PARENT_REVISION)
    with engine.begin() as conn:
        kind, archived = conn.execute(
            text("SELECT kind, is_archived FROM finance_accounts WHERE id = 'a1'")
        ).one()
    assert (kind, archived) == ("bank", 1)  # never money on hand after a downgrade
