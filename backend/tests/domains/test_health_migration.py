from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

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
    assert ScriptDirectory.from_config(config).get_heads() == [
        "2026_07_30_whole_health_open_issues"
    ]
