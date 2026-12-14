"""Money ledger migration up/down (#326).

Mirrors the other domain migration tests: migrate a scratch DB to the parent
revision, then to head, assert the additive schema (including the detached task
reference with no foreign key), and downgrade to prove the rollback is real.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_10_30_comments_note_parent"
FINANCE_REVISION = "2026_10_30_finance_ledger"

TABLES = {
    "finance_accounts": {
        "id",
        "user_id",
        "name",
        "kind",
        "institution",
        "last4",
        "balance_minor",
        "currency",
        "is_archived",
        "created_at",
        "updated_at",
    },
    "finance_heads": {
        "id",
        "user_id",
        "name",
        "sort_order",
        "is_archived",
        "created_at",
        "updated_at",
    },
    "finance_transactions": {
        "id",
        "user_id",
        "occurred_on",
        "amount_minor",
        "my_share_minor",
        "currency",
        "direction",
        "one_off",
        "head_id",
        "account_id",
        "merchant",
        "note",
        "source",
        "status",
        "external_ref",
        "task_id",
        "deleted_at",
        "created_at",
        "updated_at",
    },
    "finance_task_budgets": {
        "id",
        "user_id",
        "task_id",
        "planned_minor",
        "planned_head_id",
        "currency",
        "created_at",
        "updated_at",
    },
    "finance_bills": {
        "id",
        "user_id",
        "name",
        "amount_minor",
        "due_on",
        "recurrence",
        "is_active",
        "head_id",
        "account_id",
        "currency",
        "created_at",
        "updated_at",
    },
    "finance_settings": {
        "id",
        "user_id",
        "payday_day",
        "buffer_minor",
        "currency",
        "created_at",
        "updated_at",
    },
}


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "finance.db"
    url = f"sqlite:///{database_path}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def test_finance_migration_is_on_the_single_head():
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = {rev.revision for rev in script.walk_revisions()}
    assert FINANCE_REVISION in revisions
    assert len(script.get_heads()) == 1


def test_finance_migration_creates_and_drops_the_ledger(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    inspector = inspect(engine)

    upgrade_cached(config, PARENT_REVISION)
    assert set(TABLES).isdisjoint(set(inspector.get_table_names()))

    command.upgrade(config, "head")
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert set(TABLES) <= tables

    for table, expected_columns in TABLES.items():
        columns = {column["name"] for column in inspector.get_columns(table)}
        assert columns >= expected_columns, table

    transaction_indexes = {index["name"] for index in inspector.get_indexes("finance_transactions")}
    assert "uq_finance_transactions_user_source_ref" in transaction_indexes
    assert "ix_finance_transactions_user_date" in transaction_indexes
    # Composite owner-scoped indexes cover the queries; the redundant singles
    # and the duplicate task-budget index were removed.
    assert "ix_finance_transactions_head_id" not in transaction_indexes
    assert "ix_finance_transactions_account_id" not in transaction_indexes
    assert "ix_finance_task_budgets_user_task" not in {
        index["name"] for index in inspector.get_indexes("finance_task_budgets")
    }

    # Non-negative money is enforced at the database boundary too.
    bill_checks = {check["name"] for check in inspector.get_check_constraints("finance_bills")}
    assert {"ck_finance_bills_recurrence", "ck_finance_bills_amount"} <= bill_checks
    budget_checks = {
        check["name"] for check in inspector.get_check_constraints("finance_task_budgets")
    }
    assert "ck_finance_task_budgets_planned" in budget_checks

    # Money's task reference is deliberately detached: no FK to tasks, so the
    # tasks retention purge cannot cascade finance history.
    budget_fks = inspector.get_foreign_keys("finance_task_budgets")
    assert all(fk["referred_table"] != "tasks" for fk in budget_fks)
    assert all(
        fk["referred_table"] != "tasks" for fk in inspector.get_foreign_keys("finance_transactions")
    )

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    assert set(TABLES).isdisjoint(set(inspector.get_table_names()))
    # Earlier domains are untouched by this migration.
    assert "tasks" in set(inspector.get_table_names())
