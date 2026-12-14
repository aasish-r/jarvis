from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from alembic import command
from app.core.models import Base
from tests.migration_db import upgrade_cached


def test_health_tables_and_unique_suggestion_source():
    expected = {
        "health_issues",
        "health_issue_aliases",
        "health_occurrences",
        "health_issue_merges",
        "health_occurrence_attachments",
        "menstrual_cycles",
        "health_connect_syncs",
        "health_connect_daily_activity",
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
        "menstrual_cycles",
        "health_connect_syncs",
        "health_connect_daily_activity",
        "visit_briefs",
    } <= set(inspector.get_table_names())
    assert any(
        constraint["column_names"] == ["source_suggestion_id"]
        for constraint in inspector.get_unique_constraints("health_occurrences")
    )
    assert "active_calories_burned" in {
        item["name"] for item in inspector.get_columns("health_connect_daily_activity")
    }
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1


def test_health_connect_migration_deletes_manual_period_history(tmp_path):
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "shared-health.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    upgrade_cached(config, "2026_08_29_slot_notification_state")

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
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM menstrual_cycles")).scalar_one() == 0
        assert "menstrual_bleed_days" not in set(inspector.get_table_names())
    assert {"source_kind", "source_record_id", "source_label", "imported_at"} <= {
        item["name"] for item in inspector.get_columns("menstrual_cycles")
    }
