"""``finance_card_statements.issuer`` holds a bank's display name (#543 W2fix item 8)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_23_retire_statement_password_bell"
REVISION = "2026_11_23_widen_card_statement_issuer"


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'issuer_width.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _issuer_length(url: str) -> int | None:
    columns = inspect(create_engine(url)).get_columns("finance_card_statements")
    return next(c["type"].length for c in columns if c["name"] == "issuer")


def test_the_migration_is_the_single_head_on_the_retired_bell():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_issuer_widens_to_80_and_back(tmp_path):
    config, url = _config(tmp_path)
    upgrade_cached(config, PARENT_REVISION)
    assert _issuer_length(url) == 16
    command.upgrade(config, REVISION)
    assert _issuer_length(url) == 80
    command.downgrade(config, PARENT_REVISION)
    assert _issuer_length(url) == 16
