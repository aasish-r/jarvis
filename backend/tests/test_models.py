from sqlalchemy import DateTime, ForeignKey, String, inspect
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, OwnedBase, TimestampMixin  # noqa: F401
from tests.conftest import engine


class SampleOwnedRow(OwnedBase, TimestampMixin):
    __tablename__ = "sample_owned_rows"

    label: Mapped[str] = mapped_column(String(50), nullable=False)


def test_owned_base_columns_and_options():
    columns = SampleOwnedRow.__table__.columns

    id_column = columns["id"]
    assert id_column.primary_key is True
    assert isinstance(id_column.type, String)
    assert id_column.type.length == 36
    assert id_column.default is not None
    assert isinstance(id_column.default.arg(None), str)

    user_id_column = columns["user_id"]
    assert user_id_column.nullable is False
    foreign_key = next(iter(user_id_column.foreign_keys))
    assert foreign_key.target_fullname == "users.id"
    assert isinstance(foreign_key, ForeignKey)

    created_at_column = columns["created_at"]
    assert isinstance(created_at_column.type, DateTime)
    assert created_at_column.server_default is not None


def test_timestamp_mixin_updated_at_options():
    updated_at_column = SampleOwnedRow.__table__.columns["updated_at"]

    assert isinstance(updated_at_column.type, DateTime)
    assert updated_at_column.server_default is not None
    assert updated_at_column.onupdate is not None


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
