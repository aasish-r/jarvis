from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from alembic import command
from app.core.models import Base


def test_health_tables_and_unique_suggestion_source():
    expected = {
        "health_issues",
        "health_issue_aliases",
        "health_occurrences",
        "health_issue_merges",
        "health_occurrence_attachments",
        "menstrual_bleed_days",
        "visit_briefs",
    }
    assert expected <= set(Base.metadata.tables)

    occurrences = Base.metadata.tables["health_occurrences"]
    assert any(
        constraint.columns.keys() == ["source_suggestion_id"]
        for constraint in occurrences.constraints
        if constraint.__class__.__name__ == "UniqueConstraint"
    )


def test_health_migration_upgrades_temporary_database(tmp_path):
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "health.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")

    command.upgrade(config, "head")

    inspector = inspect(create_engine(f"sqlite:///{database_path}"))
    assert {
        "health_issues",
        "health_issue_aliases",
        "health_occurrences",
        "health_issue_merges",
        "health_occurrence_attachments",
        "menstrual_bleed_days",
        "visit_briefs",
    } <= set(inspector.get_table_names())
    assert any(
        constraint["column_names"] == ["source_suggestion_id"]
        for constraint in inspector.get_unique_constraints("health_occurrences")
    )
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1


def test_shared_health_migration_backfills_and_blocks_unsafe_downgrade(tmp_path):
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "shared-health.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    command.upgrade(config, "2026_08_29_slot_notification_state")

    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id, email, password_hash, name, preferences, timezone) VALUES ('owner', 'owner@example.com', 'hash', 'Owner', '{}', 'Asia/Kolkata')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO health_issues (id, user_id, domain, display_name, normalized_name, primary_category) VALUES ('issue', 'owner', 'physical', 'Headache', 'headache', 'Pain')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO health_occurrences (id, user_id, issue_id, start_date, source_type) VALUES ('occurrence', 'owner', 'issue', '2026-09-01', 'direct')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO menstrual_cycles (id, user_id, start_date) VALUES ('cycle', 'owner', '2026-09-01')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO menstrual_bleed_days (id, user_id, date, flow) VALUES ('bleed', 'owner', '2026-09-01', 'light')"
            )
        )

    command.upgrade(config, "head")
    inspector = inspect(engine)
    column = next(
        item
        for item in inspector.get_columns("health_occurrences")
        if item["name"] == "recorded_by_user_id"
    )
    assert column["nullable"] is False
    with engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT recorded_by_user_id FROM health_occurrences WHERE id = 'occurrence'")
            ).scalar_one()
            == "owner"
        )
    assert any(
        foreign_key["constrained_columns"] == ["recorded_by_user_id"]
        for foreign_key in inspector.get_foreign_keys("health_occurrences")
    )
    for table, row_id in (("menstrual_cycles", "cycle"), ("menstrual_bleed_days", "bleed")):
        column = next(
            item for item in inspector.get_columns(table) if item["name"] == "recorded_by_user_id"
        )
        assert column["nullable"] is False
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text(f"SELECT recorded_by_user_id FROM {table} WHERE id = :id"), {"id": row_id}
                ).scalar_one()
                == "owner"
            )
        assert any(
            foreign_key["constrained_columns"] == ["recorded_by_user_id"]
            for foreign_key in inspector.get_foreign_keys(table)
        )

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO health_profile_access (id, owner_user_id, member_user_id, role, status, period_role) VALUES ('grant', 'owner', 'owner', 'viewer', 'pending', 'manager')"
            )
        )
    with pytest.raises(RuntimeError, match="period access grants"):
        command.downgrade(config, "2026_08_29_slot_notification_state")

    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE health_profile_access SET revoked_at = CURRENT_TIMESTAMP WHERE id = 'grant'"
            )
        )
    with pytest.raises(RuntimeError, match="period access grants"):
        command.downgrade(config, "2026_08_29_slot_notification_state")

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM health_profile_access WHERE id = 'grant'"))
        connection.execute(
            text(
                "INSERT INTO users (id, email, password_hash, name, preferences, timezone) VALUES ('collaborator', 'collaborator@example.com', 'hash', 'Collaborator', '{}', 'Asia/Kolkata')"
            )
        )
        connection.execute(
            text(
                "UPDATE health_occurrences SET recorded_by_user_id = 'collaborator' WHERE id = 'occurrence'"
            )
        )
    with pytest.raises(RuntimeError, match="collaborator-authored"):
        command.downgrade(config, "2026_08_29_slot_notification_state")

    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE health_occurrences SET recorded_by_user_id = 'owner' WHERE id = 'occurrence'"
            )
        )
    command.downgrade(config, "2026_08_29_slot_notification_state")
    assert "recorded_by_user_id" not in {
        item["name"] for item in inspect(engine).get_columns("health_occurrences")
    }
    assert "recorded_by_user_id" not in {
        item["name"] for item in inspect(engine).get_columns("menstrual_cycles")
    }
    assert "recorded_by_user_id" not in {
        item["name"] for item in inspect(engine).get_columns("menstrual_bleed_days")
    }
