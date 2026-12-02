"""Order, goals, Needs attention and day one on the Health page (#555 T4).

AC7 (order after Pin/Hide), AC8, AC9, AC10, AC20, AC22, AC23, driven through
``GET /api/health/page``. The everyday and condition builders are replaced by a
fake that emits cards for real rows, so these tests own the assembly rules only.
"""

from datetime import UTC, datetime, timedelta

from app.core.time import today as today_helper
from app.domains.fitness.weight_service import upsert_weight
from app.domains.goals.models import Goal
from app.domains.health.models import HealthIssue, HealthOccurrence, VisitBrief
from app.domains.health.page import assemble
from app.domains.health.page.contract import (
    BuiltCards,
    CardChart,
    HealthCard,
    PageScope,
    TodayFigure,
)
from app.domains.tasks.models import Task, TaskSeries


async def _register(client, email: str) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "pass", "name": email},  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


def _use_cards(monkeypatch, cards_for, today_figures=()):
    """Replace the registry with one builder returning ``cards_for(scope)``."""

    async def builder(db, scope: PageScope) -> BuiltCards:
        return BuiltCards(
            cards=[card.model_copy(deep=True) for card in cards_for(scope)],
            today=list(today_figures),
            attention=[],
            resolved=[],
        )

    monkeypatch.setattr(assemble, "CARD_BUILDERS", (builder,))


def _card(key: str, title: str, last=None, **extra) -> HealthCard:
    kind = "condition" if key.startswith("condition:") else key
    return HealthCard(key=key, kind=kind, title=title, last_activity=last, **extra)


async def _page(client, headers) -> dict:
    response = await client.get("/api/health/page", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def _goal(db, user_id: str, *, days_ago: int = 0, **fields) -> Goal:
    goal = Goal(user_id=user_id, category="health", status="active", **fields)
    db.add(goal)
    await db.flush()
    goal.created_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days_ago)
    await db.flush()
    return goal


async def _issue(db, user_id: str, name: str, episodes_on: list) -> HealthIssue:
    issue = HealthIssue(
        user_id=user_id,
        domain="physical",
        display_name=name,
        normalized_name=name.lower(),
        primary_category="Pain",
    )
    db.add(issue)
    await db.flush()
    for day in episodes_on:
        db.add(
            HealthOccurrence(
                user_id=user_id,
                recorded_by_user_id=user_id,
                issue_id=issue.id,
                start_date=day,
                source_type="direct",
            )
        )
    await db.flush()
    return issue


# --- Day one (AC10) -------------------------------------------------------


async def test_day_one_only_when_there_is_no_health_data_at_all(client, db):
    headers, user_id = await _register(client, "assemble-day-one@example.com")
    body = await _page(client, headers)
    assert body["day_one"] is True
    assert body["cards"] == body["today"] == body["needs_attention"] == body["hidden"] == []

    # A health goal is something to show: its card appears instead (AC23).
    await _goal(db, user_id, name="Get to 70 kg", target_value=70, measure="weight")
    await db.commit()
    body = await _page(client, headers)
    assert body["day_one"] is False


async def test_hiding_every_card_is_not_day_one(client, db, monkeypatch):
    headers, _ = await _register(client, "assemble-all-hidden@example.com")
    _use_cards(monkeypatch, lambda scope: [_card("sleep", "Sleep")])
    await client.put("/api/health/page/cards/sleep", headers=headers, json={"hidden": True})
    body = await _page(client, headers)
    assert body["day_one"] is False
    assert body["cards"] == []
    assert body["hidden"] == [{"key": "sleep", "title": "Sleep"}]


# --- Goals lead the page (AC20, AC23) --------------------------------------


async def test_a_goal_with_no_data_yet_shows_its_card_with_what_to_log(client, db):
    headers, user_id = await _register(client, "assemble-goal-empty@example.com")
    goal = await _goal(db, user_id, name="Get to 70 kg by March", target_value=70, measure="weight")
    await db.commit()

    body = await _page(client, headers)
    [card] = body["cards"]
    assert card["key"] == "weight"
    assert card["empty_line"] == "Log a weigh-in to start tracking toward 70 kg"
    assert card["goal"]["id"] == goal.id
    assert card["goal"]["progress"] is None
    assert card["chart"]["target"] == 70
    assert card["chart"]["range_label"]


async def test_a_weight_goal_card_leads_with_target_progress_pace_and_habits(
    client, db, monkeypatch
):
    headers, user_id = await _register(client, "assemble-goal@example.com")
    today = await today_helper(db, user_id)
    _use_cards(
        monkeypatch,
        lambda scope: [
            _card("sleep", "Sleep", today),
            _card("food", "Food", today - timedelta(days=1)),
            _card(
                "weight",
                "Weight",
                today - timedelta(days=5),
                chart=CardChart(form="line", range_label="30 days"),
            ),
        ],
        today_figures=[
            TodayFigure(text="7 h 10 m", card_key="sleep"),
            TodayFigure(text="1,640 kcal", card_key="food"),
            TodayFigure(text="72.4 kg", card_key="weight"),
        ],
    )
    goal = await _goal(
        db,
        user_id,
        days_ago=20,
        name="Get to 70 kg by March",
        target_value=70,
        target_unit="kg",
        measure="weight",
        deadline=today + timedelta(days=200),
    )
    await upsert_weight(db, user_id, 74.1, today - timedelta(days=25))
    await upsert_weight(db, user_id, 72.4, today - timedelta(days=5))
    week_start = today - timedelta(days=today.weekday())
    series = TaskSeries(
        user_id=user_id,
        title="Walk 30 min",
        freq="daily",
        interval=1,
        start_date=week_start,
        goal_id=goal.id,
    )
    db.add(series)
    await db.flush()
    db.add(
        Task(
            user_id=user_id,
            title="Walk 30 min",
            status="done",
            scheduled_date=today,
            series_id=series.id,
            goal_id=goal.id,
            completed_at=datetime.now(UTC),
        )
    )
    await db.commit()

    body = await _page(client, headers)
    assert [c["key"] for c in body["cards"]] == ["weight", "sleep", "food"]
    weight = body["cards"][0]
    assert weight["chart"]["target"] == 70
    assert weight["goal"]["progress"] == "1.7 of 4.1 kg lost"
    assert weight["goal"]["pace"] == "on"
    [habit] = weight["goal"]["habits"]
    assert habit["title"] == "Walk 30 min"
    assert habit["done"] == 1
    # The same week counts the Goals page shows for this habit.
    goals = (await client.get("/api/goals", headers=headers)).json()
    [commitment] = next(g for g in goals if g["id"] == goal.id)["commitments"]
    assert habit["planned"] == commitment["planned_this_week"]
    assert body["today"][0]["card_key"] == "weight"

    # Pinned still wins over the goal (AC7, AC20).
    await client.put("/api/health/page/cards/food", headers=headers, json={"pinned": True})
    body = await _page(client, headers)
    assert [c["key"] for c in body["cards"]] == ["food", "weight", "sleep"]
    assert body["cards"][0]["pinned"] is True

    # Hidden takes the goal card out and names it (AC7).
    await client.put("/api/health/page/cards/weight", headers=headers, json={"hidden": True})
    body = await _page(client, headers)
    assert [c["key"] for c in body["cards"]] == ["food", "sleep"]
    assert body["hidden"] == [{"key": "weight", "title": "Weight"}]
    assert all(fig["card_key"] != "weight" for fig in body["today"])


async def test_a_goal_behind_its_deadline_pace_needs_attention(client, db):
    headers, user_id = await _register(client, "assemble-behind@example.com")
    today = await today_helper(db, user_id)
    await _goal(
        db,
        user_id,
        days_ago=60,
        name="Get to 70 kg",
        target_value=70,
        measure="weight",
        deadline=today + timedelta(days=30),
    )
    await upsert_weight(db, user_id, 74.1, today - timedelta(days=61))
    await upsert_weight(db, user_id, 73.9, today)
    await db.commit()

    body = await _page(client, headers)
    weight = body["cards"][0]
    assert weight["goal"]["pace"] == "behind"
    assert weight["needs_attention"] is True
    assert body["needs_attention"] == [
        {"text": "Get to 70 kg: behind pace", "card_key": "weight", "brief_id": None}
    ]


async def test_inactive_goals_and_goals_without_a_measure_do_not_lead(client, db):
    headers, user_id = await _register(client, "assemble-inactive@example.com")
    await _goal(db, user_id, name="Read more", target_value=12)
    goal = await _goal(db, user_id, name="Old weight goal", target_value=70, measure="weight")
    goal.status = "inactive"
    await db.commit()
    assert (await _page(client, headers))["day_one"] is True


# --- Needs attention (AC9) and order (AC8) ---------------------------------


async def test_needs_attention_lists_rising_conditions_and_near_briefs(client, db, monkeypatch):
    headers, user_id = await _register(client, "assemble-attention@example.com")
    today = await today_helper(db, user_id)
    last_week = today - timedelta(days=today.weekday() + 3)
    rising = await _issue(db, user_id, "Lower-back pain", [today, today])
    steady = await _issue(db, user_id, "Knee ache", [today, last_week])
    quiet = await _issue(db, user_id, "Migraine", [last_week - timedelta(days=30)])
    near = VisitBrief(
        user_id=user_id,
        domain="physical",
        title="GP visit",
        appointment_date=today + timedelta(days=3),
        date_from=today - timedelta(days=30),
        date_to=today,
        issue_ids=[quiet.id],
    )
    far = VisitBrief(
        user_id=user_id,
        domain="physical",
        title="Physio",
        appointment_date=today + timedelta(days=10),
        date_from=today - timedelta(days=30),
        date_to=today,
        issue_ids=[],
    )
    db.add_all([near, far])
    await db.commit()

    _use_cards(
        monkeypatch,
        lambda scope: [
            _card("sleep", "Sleep", today),
            _card(f"condition:{steady.id}", "Knee ache", today - timedelta(days=1)),
            _card(f"condition:{rising.id}", "Lower-back pain", today - timedelta(days=2)),
            _card(f"condition:{quiet.id}", "Migraine", today - timedelta(days=40)),
        ],
    )
    body = await _page(client, headers)
    rows = body["needs_attention"]
    assert [r["brief_id"] for r in rows] == [near.id, None]
    assert rows[0]["text"].startswith("GP visit")
    assert rows[1]["card_key"] == f"condition:{rising.id}"
    assert "2 episodes this week, 0 last week" in rows[1]["text"]
    # AC8: needs attention first, then most recent activity.
    assert [c["key"] for c in body["cards"]] == [
        f"condition:{rising.id}",
        f"condition:{quiet.id}",
        "sleep",
        f"condition:{steady.id}",
    ]

    # A hidden card's row goes with it.
    await client.put(
        f"/api/health/page/cards/condition:{rising.id}", headers=headers, json={"hidden": True}
    )
    rows = (await _page(client, headers))["needs_attention"]
    assert [r["brief_id"] for r in rows] == [near.id]


async def test_needs_attention_caps_at_three_and_is_absent_when_nothing_qualifies(
    client, db, monkeypatch
):
    headers, user_id = await _register(client, "assemble-cap@example.com")
    today = await today_helper(db, user_id)
    issues = [await _issue(db, user_id, f"Issue {n}", [today]) for n in range(4)]
    calm = await _issue(db, user_id, "Calm", [today - timedelta(days=60)])
    await db.commit()

    _use_cards(
        monkeypatch,
        lambda scope: [_card(f"condition:{i.id}", i.display_name, today) for i in issues],
    )
    body = await _page(client, headers)
    assert len(body["needs_attention"]) == 3

    _use_cards(monkeypatch, lambda scope: [_card(f"condition:{calm.id}", "Calm", today)])
    body = await _page(client, headers)
    assert body["needs_attention"] == []
    assert body["cards"][0]["needs_attention"] is False


async def test_today_line_caps_at_four(client, db, monkeypatch):
    headers, _ = await _register(client, "assemble-today@example.com")
    _use_cards(
        monkeypatch,
        lambda scope: [_card("sleep", "Sleep")],
        today_figures=[TodayFigure(text=f"figure {n}", card_key="sleep") for n in range(6)],
    )
    body = await _page(client, headers)
    assert len(body["today"]) == 4
