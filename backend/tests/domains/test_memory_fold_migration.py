"""The Guidelines and Learnings fold migration (#552, AC10).

Runs a scratch SQLite DB to the scoped-memory revision, seeds guidelines, learnings,
evidence, block feedback and pending suggestions, then upgrades through the fold:
every active guideline is a Planning rule with its weekdays, every active learning a
Planning lesson, the old tables and ``session_feedback.learning_id`` are gone and the
retired suggestions are dismissed. The downgrade recreates the empty tables and the
column and keeps the copied memories.
"""

import json
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from alembic import command
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_12_01_scoped_memory"
FOLD_REVISION = "2026_12_01_fold_guidelines_learnings"
DROPPED_TABLES = {"guidelines", "learnings", "learning_evidence"}
LONG_LESSON = "Keep the first hour for deep work. " * 15  # ~525 chars, over 500


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'fold.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _tables(engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _columns(engine, table: str) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(table)}


def _seed(connection) -> None:
    connection.execute(
        text(
            "INSERT INTO users (id, email, password_hash, name, preferences, timezone) "
            "VALUES ('user-1', 'fold@example.com', 'hash', 'Fold', '{}', 'Asia/Kolkata')"
        )
    )
    # The owner already told Jarvis one of these as a memory.
    connection.execute(
        text(
            "INSERT INTO memories (id, user_id, text, category, domain, kind, source, status) "
            "VALUES ('m-existing', 'user-1', 'Walk after lunch', 'other', 'everywhere', "
            "'fact', 'user_stated', 'active')"
        )
    )
    guidelines = [
        ("g-weekdays", "generic", "MTWTF--", "active", True, {"text": "No meetings before 10"}),
        ("g-every-day", "generic", "MTWTFSS", "active", False, {"text": "Stretch hourly"}),
        ("g-duplicate", "generic", "MTWTFSS", "active", False, {"text": "walk after  lunch"}),
        ("g-off", "generic", "-------", "active", False, {"text": "No meetings after 6pm"}),
        ("g-archived", "generic", "MTWTFSS", "archived", False, {"text": "Old rule"}),
        # Written before guidelines were text-first (7dc4185b).
        (
            "g-budget",
            "time_budget",
            "MTWTF--",
            "active",
            False,
            {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 240,
                "period": "daily",
            },
        ),
        (
            "g-legacy-rule",
            "rule",
            "MTWTFSS",
            "active",
            True,
            {"kind": "rule", "type": "no_meetings_after", "start_time": "18:00"},
        ),
    ]
    for gid, kind, mask, status, is_hard, params in guidelines:
        connection.execute(
            text(
                "INSERT INTO guidelines (id, user_id, kind, is_hard, dow_mask, status, params) "
                "VALUES (:id, 'user-1', :kind, :hard, :mask, :status, :params)"
            ),
            {
                "id": gid,
                "kind": kind,
                "hard": is_hard,
                "mask": mask,
                "status": status,
                "params": json.dumps(params),
            },
        )
    connection.execute(
        text(
            "INSERT INTO input_sources (id, user_id, type, content, date, extraction_status) "
            "VALUES ('js-1', 'user-1', 'journal', 'Entry', '2026-11-29', 'done')"
        )
    )
    learnings = [
        ("l-short", "Protect mornings", "Deep work lands before the inbox.", "active"),
        ("l-long", "Long one", LONG_LESSON, "active"),
        ("l-archived", "Gone", "Archived lesson", "archived"),
    ]
    for lid, title, lesson, status in learnings:
        connection.execute(
            text(
                "INSERT INTO learnings (id, user_id, title, lesson, status) "
                "VALUES (:id, 'user-1', :title, :lesson, :status)"
            ),
            {"id": lid, "title": title, "lesson": lesson, "status": status},
        )
    connection.execute(
        text(
            "INSERT INTO learnings (id, user_id, title, lesson, status, input_source_id) "
            "VALUES ('l-journal', 'user-1', 'Sleep', 'Screens off by 10', 'active', 'js-1')"
        )
    )
    connection.execute(
        text(
            "INSERT INTO learning_evidence (id, learning_id, user_id, occurred_on, polarity, "
            "summary) VALUES ('ev-1', 'l-short', 'user-1', '2026-11-30', 'followed', 'Calm')"
        )
    )
    connection.execute(
        text(
            "INSERT INTO time_blocks (id, user_id, block_type, source, starts_at, ends_at, "
            "title, status) VALUES ('block-1', 'user-1', 'focus', 'manual', "
            "'2026-11-30 09:00:00', '2026-11-30 10:00:00', 'Write', 'done')"
        )
    )
    connection.execute(
        text(
            "INSERT INTO session_feedback (id, user_id, time_block_id, note, learning_id) "
            "VALUES ('fb-1', 'user-1', 'block-1', 'Mornings work', 'l-short')"
        )
    )
    suggestions = [
        ("s-learning", "learning", "pending"),
        ("s-evidence", "learning_evidence", "pending"),
        ("s-approved", "learning", "approved"),
        ("s-task", "task", "pending"),
    ]
    for sid, kind, status in suggestions:
        connection.execute(
            text(
                "INSERT INTO suggestions (id, user_id, type, body_text, parsed_data, status) "
                "VALUES (:id, 'user-1', :type, 'Body', :data, :status)"
            ),
            {"id": sid, "type": kind, "status": status, "data": json.dumps({"k": "v"})},
        )


def _memories(engine) -> dict[str, dict]:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT text, domain, kind, category, schedule, source, status, "
                "source_ref_type, source_ref_id, source_quote FROM memories "
                "WHERE source_ref_id IS NOT NULL"
            )
        ).mappings()
        return {row["source_ref_id"]: dict(row) for row in rows}


def test_fold_is_the_single_head():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    # Later revisions may follow the fold; it stays on the one linear history.
    heads = script.get_heads()
    assert len(heads) == 1
    assert FOLD_REVISION in {rev.revision for rev in script.walk_revisions("base", heads[0])}
    assert script.get_revision(FOLD_REVISION).down_revision == PARENT_REVISION


def test_fold_copies_active_guidelines_and_learnings_then_drops_them(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    upgrade_cached(config, PARENT_REVISION)
    with engine.begin() as connection:
        _seed(connection)

    command.upgrade(config, FOLD_REVISION)

    copied = _memories(engine)
    # g-duplicate matches the owner's existing memory, so it is not copied again;
    # l-short is keyed by its block feedback, l-journal by its journal entry.
    assert set(copied) == {
        "g-weekdays",
        "g-every-day",
        "g-off",
        "g-budget",
        "g-legacy-rule",
        "fb-1",
        "l-long",
        "js-1",
    }
    with engine.connect() as connection:
        walks = connection.execute(
            text("SELECT COUNT(*) FROM memories WHERE lower(text) LIKE 'walk after%'")
        ).scalar_one()
    assert walks == 1

    weekdays = copied["g-weekdays"]
    assert weekdays["text"] == "No meetings before 10"
    assert (weekdays["domain"], weekdays["kind"]) == ("planning", "rule")
    assert json.loads(weekdays["schedule"]) == {"weekdays": [0, 1, 2, 3, 4]}
    assert weekdays["source"] == "user_stated"
    assert weekdays["status"] == "active"
    assert weekdays["source_ref_type"] == "guideline"
    # A rule on every day carries no schedule: no weekdays means every day.
    assert copied["g-every-day"]["schedule"] is None
    assert copied["g-every-day"]["kind"] == "rule"
    # Off on every day: kept, but it never loads (not a rule for every day).
    assert copied["g-off"]["domain"] == "looked_up"
    # Older structured guidelines are worded from their params.
    assert copied["g-budget"]["text"] == "4 hours of deep work a day"
    assert json.loads(copied["g-budget"]["schedule"]) == {"weekdays": [0, 1, 2, 3, 4]}
    assert copied["g-legacy-rule"]["text"] == "No meetings after 18:00"

    # A learning from block feedback points at the feedback and quotes its note.
    short = copied["fb-1"]
    assert short["text"] == "Protect mornings: Deep work lands before the inbox."
    assert (short["domain"], short["kind"]) == ("planning", "lesson")
    assert (short["source_ref_type"], short["source_quote"]) == (
        "session_feedback",
        "Mornings work",
    )
    # A learning approved from the journal keeps that provenance.
    journal = copied["js-1"]
    assert (journal["source"], journal["source_ref_type"]) == ("journal_extracted", "input_source")
    assert journal["text"] == "Sleep: Screens off by 10"
    # "title: lesson" would pass 500 characters, so the lesson stands alone.
    long = copied["l-long"]
    assert not long["text"].startswith("Long one")
    assert long["text"] == " ".join(LONG_LESSON.split())[:500]

    tables = _tables(engine)
    assert not (DROPPED_TABLES & tables)
    assert "learning_id" not in _columns(engine, "session_feedback")
    with engine.connect() as connection:
        feedback = connection.execute(
            text("SELECT note FROM session_feedback WHERE id = 'fb-1'")
        ).scalar_one()
        statuses = dict(
            connection.execute(text("SELECT id, status FROM suggestions")).tuples().all()
        )
        dismissed = json.loads(
            connection.execute(
                text("SELECT parsed_data FROM suggestions WHERE id = 's-learning'")
            ).scalar_one()
        )
    assert feedback == "Mornings work"
    assert statuses == {
        "s-learning": "dismissed",
        "s-evidence": "dismissed",
        "s-approved": "approved",
        "s-task": "pending",
    }
    assert dismissed == {"k": "v", "resolved_by": "system"}


def test_fold_downgrade_recreates_empty_tables_and_keeps_memories(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    upgrade_cached(config, PARENT_REVISION)
    with engine.begin() as connection:
        _seed(connection)
    command.upgrade(config, FOLD_REVISION)

    command.downgrade(config, PARENT_REVISION)

    assert _tables(engine) >= DROPPED_TABLES
    assert "learning_id" in _columns(engine, "session_feedback")
    with engine.connect() as connection:
        for table in DROPPED_TABLES:
            assert connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one() == 0
    assert set(_memories(engine)) == {
        "g-weekdays",
        "g-every-day",
        "g-off",
        "g-budget",
        "g-legacy-rule",
        "fb-1",
        "l-long",
        "js-1",
    }

    # The recreated tables take writes again, and the round trip is repeatable.
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO guidelines (id, user_id, kind, params) "
                "VALUES ('g-new', 'user-1', 'generic', '{\"text\": \"Again\"}')"
            )
        )
    command.upgrade(config, FOLD_REVISION)
    assert "Again" in {row["text"] for row in _memories(engine).values()}


async def test_guidelines_and_learnings_api_is_gone(client, sample_user):
    """AC10: the old routes, including ``/api/learnings/evidence``, no longer exist."""
    from app.core.auth.service import create_token

    headers = {"Authorization": f"Bearer {create_token(sample_user.id)}"}
    for path in ("/api/guidelines", "/api/learnings", "/api/learnings/evidence"):
        response = await client.get(path, headers=headers)
        assert response.status_code == 404, path
