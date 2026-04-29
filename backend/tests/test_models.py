from sqlalchemy import inspect

from app.core.models import Base  # noqa: F401
from tests.conftest import engine


async def test_all_tables_created(db):
    """Verify all 10 app tables exist."""
    async with engine.connect() as conn:
        table_names = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())

    expected = {
        "users",
        "input_sources",
        "goals",
        "tasks",
        "physical_fitness_logs",
        "nutrition_logs",
        "sleep_logs",
        "mental_fitness_logs",
        "generic_events",
        "ai_audit_logs",
    }
    assert expected.issubset(set(table_names))
