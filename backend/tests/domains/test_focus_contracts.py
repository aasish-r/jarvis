"""#557 Wave 0 contracts: focus habits gone, the pause record, pause_enabled, 501 stubs.

The routes in this file answer 501 until their owners land (T2 the focus week and
target offer, T3 the pause, T6 the coaching focus reads); these tests pin the
shapes and the auth plane, not the behaviour.
"""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text

from alembic import command
from app.core.auth.service import create_token
from app.domains.mental.models import FocusPause
from app.domains.wellbeing.models import WellbeingDevice, WellbeingTrackedDomain
from app.main import app
from tests.migration_db import upgrade_cached

BACKEND = Path(__file__).parents[2]
REVISION = "2026_12_04_focus_coaching"
PARENT_REVISION = "2026_12_02_health_page"


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _pair_device(client, user_id: str) -> str:
    code = (await client.post("/api/wellbeing/link", headers=_headers(user_id))).json()["code"]
    exchange = await client.post(
        "/api/wellbeing/exchange", json={"code": code, "device_name": "Pixel"}
    )
    return exchange.json()["token"]


# --- migration -----------------------------------------------------------------


def _alembic(tmp_path: Path) -> tuple[Config, str]:
    config = Config(str(BACKEND / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'focus-coaching.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def test_migration_drops_habits_adds_pauses_and_pause_switch(tmp_path):
    config, url = _alembic(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id, email, password_hash, name, preferences, timezone) "
                "VALUES ('user-1', 'focus@example.com', 'hash', 'F', '{}', 'Asia/Kolkata')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO mental_focus_habits (id, user_id, title, active, sort_rank) "
                "VALUES ('habit-1', 'user-1', 'Phone away', 1, 0)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO wellbeing_tracked_domains "
                "(id, user_id, kind, domain, category, enabled, capture_titles) "
                "VALUES ('td-1', 'user-1', 'web', 'reddit.com', 'social', 1, 1)"
            )
        )

    command.upgrade(config, REVISION)
    tables = set(inspect(engine).get_table_names())
    assert "mental_focus_habits" not in tables
    assert "mental_focus_habit_completions" not in tables
    assert "mental_focus_pauses" in tables
    pause_fks = {
        fk["referred_table"]: fk for fk in inspect(engine).get_foreign_keys("mental_focus_pauses")
    }
    assert pause_fks["wellbeing_devices"]["options"].get("ondelete") == "CASCADE"
    assert pause_fks["time_blocks"]["options"].get("ondelete") == "SET NULL"
    with engine.begin() as connection:
        # An existing tracked item gets the default: it pauses.
        assert (
            connection.execute(
                text("SELECT pause_enabled FROM wellbeing_tracked_domains WHERE id = 'td-1'")
            ).scalar_one()
            == 1
        )

    command.downgrade(config, PARENT_REVISION)
    tables = set(inspect(engine).get_table_names())
    assert "mental_focus_pauses" not in tables
    assert "mental_focus_habits" in tables
    with engine.begin() as connection:
        # The habit data does not come back.
        assert (
            connection.execute(text("SELECT COUNT(*) FROM mental_focus_habits")).scalar_one() == 0
        )
    columns = {c["name"] for c in inspect(engine).get_columns("wellbeing_tracked_domains")}
    assert "pause_enabled" not in columns


# --- boundaries ------------------------------------------------------------------


def _imports(package: Path) -> set[str]:
    names: set[str] = set()
    for path in package.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module)
            elif isinstance(node, ast.Import):
                names.update(alias.name for alias in node.names)
    return names


def test_wellbeing_never_imports_mental_and_mental_never_imports_coaching():
    domains = BACKEND / "app" / "domains"
    assert not any(m.startswith("app.domains.mental") for m in _imports(domains / "wellbeing"))
    assert not any(m.startswith("app.domains.coaching") for m in _imports(domains / "mental"))


# --- the wellbeing wipe deletes pauses ------------------------------------------


async def test_wellbeing_wipe_deletes_focus_pauses(client, db, sample_user):
    device = WellbeingDevice(user_id=sample_user.id, name="Pixel", token_hash="HASH")
    db.add(device)
    await db.flush()
    db.add(
        FocusPause(
            user_id=sample_user.id,
            device_id=device.id,
            occurred_at=datetime(2026, 12, 4, 10, 0, tzinfo=UTC).replace(tzinfo=None),
            platform="android",
            app_package="com.instagram.android",
            outcome="answered",
            answer="not sure how to start",
            theme="not sure how to start",
            reason="unclear",
        )
    )
    await db.flush()

    res = await client.post("/api/wellbeing/wipe", headers=_headers(sample_user.id))

    assert res.status_code == 200
    assert (await db.execute(select(FocusPause))).scalars().all() == []
    assert (await db.execute(select(WellbeingDevice))).scalars().all() == []


# --- tracked items: pause_enabled -----------------------------------------------


async def test_tracked_items_carry_pause_enabled(client, db, sample_user):
    headers = _headers(sample_user.id)

    created = await client.post(
        "/api/wellbeing/domains", headers=headers, json={"domain": "reddit.com"}
    )
    assert created.status_code == 200
    assert created.json()["pause_enabled"] is True

    app_created = await client.post(
        "/api/wellbeing/domains",
        headers=headers,
        json={"app_package": "com.instagram.android", "pause_enabled": False},
    )
    assert app_created.json()["pause_enabled"] is False

    switched = await client.post(
        "/api/wellbeing/domains",
        headers=headers,
        json={"domain": "reddit.com", "pause_enabled": False, "category": "professional"},
    )
    assert switched.json()["pause_enabled"] is False
    assert switched.json()["category"] == "professional"

    listed = (await client.get("/api/wellbeing/domains", headers=headers)).json()
    assert {row["pause_enabled"] for row in listed} == {False}
    rows = (await db.execute(select(WellbeingTrackedDomain))).scalars().all()
    assert all(row.pause_enabled is False for row in rows)


# --- routes exist with their auth plane and answer 501 until implemented ---------


async def test_focus_week_and_target_routes_use_the_user_plane(client, sample_user):
    headers = _headers(sample_user.id)

    week = await client.get("/api/mental/focus-week?start=2026-12-01&period=month", headers=headers)
    accept = await client.post(
        "/api/mental/target/accept",
        headers=headers,
        json={"direction": "raise", "to_minutes": 135},
    )

    assert week.status_code == 200
    # No offer is on the table, so accepting one conflicts.
    assert accept.status_code == 409
    assert (
        await client.get("/api/mental/focus-week?period=year", headers=headers)
    ).status_code == 422
    assert (await client.get("/api/mental/focus-week")).status_code in {401, 403}


async def test_pause_routes_use_the_device_token(client, sample_user):
    token = await _pair_device(client, sample_user.id)
    device = {"Authorization": f"Bearer {token}"}

    context = await client.get("/api/mental/pause/context", headers=device)
    # "back" needs no model call; answered pauses are covered in test_focus_pause.py.
    recorded = await client.post(
        "/api/mental/pause",
        headers=device,
        json={"outcome": "back", "platform": "android", "app_package": "com.instagram.android"},
    )

    assert context.status_code == 200
    assert recorded.status_code == 200
    # A user JWT is not a device token.
    assert (
        await client.get("/api/mental/pause/context", headers=_headers(sample_user.id))
    ).status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"outcome": "answered", "platform": "web", "domain": "reddit.com"},
        {"outcome": "skip", "platform": "web", "domain": "reddit.com", "answer": "bored"},
        {"outcome": "back", "platform": "web"},
        {
            "outcome": "back",
            "platform": "web",
            "domain": "reddit.com",
            "app_package": "com.reddit.frontpage",
        },
        {"outcome": "later", "platform": "web", "domain": "reddit.com"},
    ],
)
async def test_pause_request_is_validated(client, sample_user, body):
    token = await _pair_device(client, sample_user.id)

    res = await client.post(
        "/api/mental/pause", headers={"Authorization": f"Bearer {token}"}, json=body
    )

    assert res.status_code == 422


async def test_coaching_focus_routes_use_the_user_plane(client, sample_user):
    headers = _headers(sample_user.id)

    change = await client.get("/api/coaching/focus/change", headers=headers)
    next_pattern = await client.get("/api/coaching/focus/next", headers=headers)
    accept = await client.post(
        "/api/coaching/focus/next/accept", headers=headers, json={"pattern_id": "focus:timing"}
    )
    empty_accept = await client.post("/api/coaching/focus/next/accept", headers=headers, json={})

    assert change.status_code == 200
    assert next_pattern.status_code == 200
    # No such pattern is on offer for a fresh account.
    assert accept.status_code == 404
    assert empty_accept.status_code == 422


# --- the published shapes ----------------------------------------------------------


def _schema_props(name: str) -> set[str]:
    return set(app.openapi()["components"]["schemas"][name]["properties"])


def test_openapi_publishes_the_focus_contracts():
    paths = app.openapi()["paths"]
    for path, method in (
        ("/api/mental/focus-week", "get"),
        ("/api/mental/focus-day", "get"),
        ("/api/mental/target/accept", "post"),
        ("/api/mental/pause/context", "get"),
        ("/api/mental/pause", "post"),
        ("/api/coaching/focus/change", "get"),
        ("/api/coaching/focus/next", "get"),
        ("/api/coaching/focus/next/accept", "post"),
    ):
        assert method in paths[path], path
    assert not any(path.startswith("/api/mental/focus-habits") for path in paths)

    assert {
        "figures",
        "days",
        "in_focus_apps",
        "outside_apps",
        "outside_totals",
        "target",
        "lessons",
        "why",
    } <= _schema_props("FocusWeekResponse")
    assert {
        "focused_minutes",
        "target_days_hit",
        "in_focus_opens",
        "follow_through",
        "avg_focus_rating",
    } <= _schema_props("FocusFigures")
    assert {"done", "dropped", "previous_done", "previous_dropped"} == _schema_props(
        "FocusFollowThroughFigure"
    )
    assert {
        "focused_min",
        "target_min",
        "in_focus_opens",
        "in_focus_minutes",
        "outside_minutes",
        "outside_opens",
    } <= _schema_props("FocusWeekDay")
    assert {"breaker_app", "first_slip_minute", "check_in"} <= _schema_props("FocusTodayBlock")
    assert {"running", "windows", "change", "shortcuts", "tracked"} <= _schema_props(
        "PauseContextResponse"
    )
    assert {"reply", "theme", "open_minutes"} <= _schema_props("PauseResponse")
    assert "lesson_offer" in _schema_props("WeeklyReviewDraftOut")
    assert "source" in _schema_props("WeeklyReviewPatternOut")
    assert "pause_enabled" in _schema_props("TrackedDomainResponse")


@pytest.mark.parametrize(
    ("platform", "identifier"),
    [("web", {"app_package": "com.instagram.android"}), ("android", {"domain": "reddit.com"})],
)
def test_pause_request_ties_platform_to_its_identifier(platform, identifier):
    """A web pause names a site and an android pause names an app; a mismatch is refused."""
    from pydantic import ValidationError

    from app.domains.mental.schemas import PauseRequest

    with pytest.raises(ValidationError):
        PauseRequest(outcome="back", platform=platform, **identifier)
