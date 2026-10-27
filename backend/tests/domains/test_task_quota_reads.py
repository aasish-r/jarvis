"""T4 (#276): the derived quota card on the board and the week summary read.

A quota is never a Task row, so the board cannot show it as a zone card. Instead
the board read composes a derived card per active quota while the current
period's target is unmet; once met the card leaves the board, while the week
summary read (``GET /api/tasks/quotas``) keeps stating the count.
"""

from datetime import timedelta

from app.core.auth.service import create_token
from app.core.time import today as today_helper


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _create_quota(client, user, target: int = 3, title: str = "Work out") -> dict:
    res = await client.post(
        "/api/tasks",
        headers=_headers(user.id),
        json={
            "title": title,
            "repeat": {"cadence": "quota", "period": "week", "target_count": target},
        },
    )
    assert res.status_code == 200, res.text
    return res.json()


async def _log(client, user, series_id: str, *, date: str | None = None):
    return await client.post(
        f"/api/tasks/series/{series_id}/log",
        headers=_headers(user.id),
        json={"date": date} if date else {},
    )


async def test_the_board_shows_one_derived_card_and_no_task_in_a_zone(client, sample_user):
    user = sample_user
    created = await _create_quota(client, user)

    res = await client.get("/api/tasks/whiteboard", headers=_headers(user.id))

    assert res.status_code == 200, res.text
    body = res.json()
    [quota] = body["quotas"]
    assert quota["series_id"] == created["series_id"]
    assert quota["title"] == "Work out"
    assert (quota["done_count"], quota["target_count"], quota["remaining"]) == (0, 3, 3)
    assert quota["progress_label"] == "0 of 3 this week · 3 left"
    assert quota["cadence_label"] == "3 times a week"
    # Derived, not a row: no zone card was invented for the plan.
    for zone in body["zones"].values():
        assert all(card["title"] != "Work out" for card in zone)
    assert body["counts"]["today"] == 0


async def test_a_log_updates_the_card_and_the_week_read(client, sample_user):
    user = sample_user
    created = await _create_quota(client, user)
    logged = await _log(client, user, created["series_id"])
    assert logged.status_code == 200

    board = (await client.get("/api/tasks/whiteboard", headers=_headers(user.id))).json()
    [quota] = board["quotas"]
    assert (quota["done_count"], quota["remaining"]) == (1, 2)
    assert quota["progress_label"] == "1 of 3 this week · 2 left"
    # The completion itself is ordinary evidence in CROSSED OFF.
    assert [card["title"] for card in board["zones"]["crossed_off"]] == ["Work out"]

    week = await client.get("/api/tasks/quotas", headers=_headers(user.id))
    assert week.status_code == 200, week.text
    assert [(card["done_count"], card["target_count"]) for card in week.json()] == [(1, 3)]


async def test_the_card_leaves_the_board_when_met_but_the_week_read_keeps_it(client, sample_user):
    user = sample_user
    unmet = await _create_quota(client, user, target=2)
    assert (await _log(client, user, unmet["series_id"])).status_code == 200
    board = (await client.get("/api/tasks/whiteboard", headers=_headers(user.id))).json()
    assert board["quotas"][0]["remaining"] == 1

    # A target of 1 is met by a single log: use a fresh quota to prove the card
    # leaves the board while the week line keeps stating the count.
    met = await _create_quota(client, user, target=1, title="Stretch")
    assert (await _log(client, user, met["series_id"])).status_code == 200

    board = (await client.get("/api/tasks/whiteboard", headers=_headers(user.id))).json()
    titles = [quota["title"] for quota in board["quotas"]]
    assert "Stretch" not in titles
    assert "Work out" in titles

    week = (await client.get("/api/tasks/quotas", headers=_headers(user.id))).json()
    met_card = next(card for card in week if card["title"] == "Stretch")
    assert met_card["met"] is True
    assert met_card["progress_label"] == "1 of 1 this week"


async def test_a_quota_created_mid_week_still_appears_in_the_week_read(client, db, sample_user):
    """The Tasks week view asks with the week's Monday; a mid-week quota counts."""
    user = sample_user
    await _create_quota(client, user)
    today_d = await today_helper(db, user.id)
    monday = today_d - timedelta(days=today_d.weekday())

    res = await client.get(
        f"/api/tasks/quotas?date={monday.isoformat()}", headers=_headers(user.id)
    )

    assert res.status_code == 200, res.text
    [card] = res.json()
    assert card["period_start"] <= today_d.isoformat() < card["period_end"]


async def test_the_week_read_accepts_an_explicit_local_day(client, db, sample_user):
    user = sample_user
    await _create_quota(client, user)
    today_d = await today_helper(db, user.id)

    current = await client.get(
        f"/api/tasks/quotas?date={today_d.isoformat()}", headers=_headers(user.id)
    )
    before_start = await client.get(
        f"/api/tasks/quotas?date={(today_d - timedelta(days=7)).isoformat()}",
        headers=_headers(user.id),
    )

    assert current.status_code == 200, current.text
    [card] = current.json()
    assert card["period_start"] <= today_d.isoformat() < card["period_end"]
    # A quota does not exist before the day it started.
    assert before_start.status_code == 200
    assert before_start.json() == []


async def test_logging_declares_the_tasks_effect(client, db, sample_user):
    user = sample_user
    created = await _create_quota(client, user)
    res = await _log(client, user, created["series_id"])
    assert res.status_code == 200
    assert "tasks" in (res.headers.get("x-data-effects") or "")


async def test_a_quota_with_a_goal_keeps_the_link_on_the_card(client, sample_user):
    user = sample_user
    goal = await client.post(
        "/api/goals",
        headers=_headers(user.id),
        json={"name": "Be healthy", "category": "general"},
    )
    goal_id = goal.json()["id"]
    res = await client.post(
        "/api/tasks",
        headers=_headers(user.id),
        json={
            "title": "Work out",
            "goal_id": goal_id,
            "repeat": {"cadence": "quota", "period": "week", "target_count": 3},
        },
    )
    assert res.status_code == 200, res.text
    board = (await client.get("/api/tasks/whiteboard", headers=_headers(user.id))).json()
    assert board["quotas"][0]["goal_id"] == goal_id
