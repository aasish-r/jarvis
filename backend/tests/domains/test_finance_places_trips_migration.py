"""Places-and-trips migration up/down on a scratch DB (#361)."""

from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_16_finance_holdings"
REVISION = "2026_11_16_finance_places_trips"


def test_places_trips_migration_up_and_down(tmp_path):
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'trips.db'}"
    config.set_main_option("sqlalchemy.url", url)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    assert "home_city" not in {c["name"] for c in inspect(engine).get_columns("finance_settings")}

    command.upgrade(config, REVISION)
    inspector = inspect(engine)
    assert "home_city" in {c["name"] for c in inspector.get_columns("finance_settings")}
    assert "trip_opt_out" in {c["name"] for c in inspector.get_columns("finance_transactions")}

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    assert "home_city" not in {c["name"] for c in inspector.get_columns("finance_settings")}
    assert "trip_opt_out" not in {c["name"] for c in inspector.get_columns("finance_transactions")}
