"""Tests for the device-token planner routes the Android Today tab uses (#141).

Covers:
1. GET /device/tasks returns due tasks with their life area, inside the additive
   `{tasks, quotas}` envelope.
2. GET /device/tasks is owner-scoped and excludes completed/deleted/not-due rows.
3. GET /device/tasks and web GET /planner/day answer the same day question through
   the tasks domain's one named read (parity, including threshold semantics).
4. POST /device/slots/{id}/complete marks a slot done without a Conversation message.
5. POST /device/slots/{id}/complete is owner-scoped and rejects an already-done slot.
6. POST /device/tasks creates a task from the Today tab's "+ Add task".
7. The envelope carries the period's unmet quota cards; POST /device/quota/{id}/log
   logs one ordinary completion and returns the recomputed card (#279).
8. All device routes reject a missing/invalid device token.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import bcrypt
import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.core.models import User
from app.core.time import today as user_today
from app.domains.planner.models import TimeBlock
from app.domains.tasks.models import Task, TaskSeries
from app.domains.wellbeing.models import WellbeingDevice


async def _device_for(db, user: User, secret: str, name: str = "Phone") -> WellbeingDevice:
    device = WellbeingDevice(
        user_id=user.id,
        name=name,
        token_hash=bcrypt.hashpw(secret.encode(), bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()
    return device


def _headers(device: WellbeingDevice, secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {device.id}.{secret}"}


async def _quota_series(
    db,
    user_id: str,
    *,
    target: int = 3,
    title: str = "Work out",
    start_date=None,
    **fields,
) -> TaskSeries:
    """A quota anchor in the user's current local week (one named shape)."""
    if start_date is None:
        today_d = await user_today(db, user_id)
        start_date = today_d - timedelta(days=today_d.weekday())
    defaults = {
        "user_id": user_id,
        "title": title,
        "freq": "weekly",
        "interval": 1,
        "start_date": start_date,
        "cadence": "quota",
        "period": "week",
        "target_count": target,
    }
    defaults.update(fields)
    series = TaskSeries(**defaults)
    db.add(series)
    await db.flush()
    return series


async def _quota_completion(db, user_id: str, series: TaskSeries, day, *, target: int = 3):
    task = Task(
        user_id=user_id,
        title=series.title,
        status="done",
        scheduled_date=day,
        series_id=series.id,
        quota_target=target,
        completed_at=datetime.now(UTC),
    )
    db.add(task)
    await db.flush()
    return task


# ---------------------------------------------------------------------------
# 1. Device tasks read — happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_tasks_returns_due_tasks_with_life_area(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    today_d = await user_today(db, sample_user.id)
    due_work = Task(
        user_id=sample_user.id,
        title="Ship the report",
        reference_number=1001,
        priority=1,
        life_area="work",
        due_date=today_d,
        status="confirmed",
    )
    unscheduled_personal = Task(
        user_id=sample_user.id,
        title="Call mum",
        reference_number=1002,
        priority=2,
        life_area="personal",
        status="confirmed",
    )
    overdue = Task(
        user_id=sample_user.id,
        title="Renew passport",
        reference_number=1003,
        priority=3,
        life_area="personal",
        due_date=today_d - timedelta(days=2),
        status="confirmed",
    )
    db.add_all([due_work, unscheduled_personal, overdue])
    await db.flush()

    res = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert res.status_code == 200, res.text
    payload = res.json()
    # The additive envelope (#279): old APKs read `tasks`; quotas are new.
    assert set(payload) == {"tasks", "quotas"}
    assert payload["quotas"] == []
    body = payload["tasks"]
    by_title = {t["title"]: t for t in body}
    assert set(by_title) == {"Ship the report", "Call mum", "Renew passport"}
    assert by_title["Ship the report"]["life_area"] == "work"
    assert by_title["Call mum"]["life_area"] == "personal"
    # Priority 1 first, then priority 2, then overdue priority 3.
    assert [t["title"] for t in body] == ["Ship the report", "Call mum", "Renew passport"]


# ---------------------------------------------------------------------------
# 2. Device tasks read — scoping and exclusions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_tasks_is_owner_scoped_and_excludes_ineligible(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    other = User(email="other-device@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()

    today_d = await user_today(db, sample_user.id)
    db.add_all(
        [
            Task(
                user_id=sample_user.id,
                title="Mine",
                reference_number=1001,
                priority=1,
                life_area="work",
                due_date=today_d,
                status="confirmed",
            ),
            Task(
                user_id=sample_user.id,
                title="Already done",
                reference_number=1002,
                priority=1,
                life_area="work",
                due_date=today_d,
                status="done",
                completed_at=datetime.now(UTC),
            ),
            Task(
                user_id=sample_user.id,
                title="Future",
                reference_number=1003,
                priority=1,
                life_area="work",
                due_date=today_d + timedelta(days=5),
                status="scheduled",
                scheduled_date=today_d + timedelta(days=5),
            ),
            Task(
                user_id=sample_user.id,
                title="Soft deleted",
                reference_number=1004,
                priority=1,
                life_area="work",
                due_date=today_d,
                status="confirmed",
                deleted_at=datetime.now(UTC),
            ),
            Task(
                user_id=other.id,
                title="Not mine",
                reference_number=1001,
                priority=1,
                life_area="work",
                due_date=today_d,
                status="confirmed",
            ),
        ]
    )
    await db.flush()

    res = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert res.status_code == 200, res.text
    assert [t["title"] for t in res.json()["tasks"]] == ["Mine"]


# ---------------------------------------------------------------------------
# 3. Web and device day reads are one predicate (parity + threshold semantics)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_tasks_and_web_planner_rail_share_one_day_read(
    client, db, sample_user, monkeypatch
):
    """The Android Today tab and the web unscheduled rail return the same rows.

    Both read ``tasks.service.plannable_tasks``, so the day predicate, the
    soft-delete/completed exclusions, and the ordering cannot drift. The web
    threshold semantics are canonical: a task is owed by *today* only if it is
    unscheduled and awaiting work, or its due/scheduled date is before today.
    """

    async def _empty_gcal(_db, _user_id, _day):
        return []

    monkeypatch.setattr("app.domains.planner.compute_day.gcal_list_events", _empty_gcal)

    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)
    today_d = await user_today(db, sample_user.id)
    db.add_all(
        [
            Task(
                user_id=sample_user.id,
                title="Unscheduled confirmed",
                reference_number=1001,
                priority=1,
                life_area="personal",
                status="confirmed",
            ),
            Task(
                user_id=sample_user.id,
                title="Overdue confirmed",
                reference_number=1002,
                priority=2,
                life_area="personal",
                due_date=today_d - timedelta(days=3),
                status="confirmed",
            ),
            Task(
                user_id=sample_user.id,
                title="Scheduled yesterday",
                reference_number=1003,
                priority=3,
                life_area="personal",
                scheduled_date=today_d - timedelta(days=1),
                status="scheduled",
            ),
            Task(
                user_id=sample_user.id,
                title="Due today confirmed",
                reference_number=1004,
                priority=4,
                life_area="personal",
                due_date=today_d,
                status="confirmed",
            ),
            Task(
                user_id=sample_user.id,
                title="Scheduled today",
                reference_number=1005,
                priority=1,
                life_area="personal",
                scheduled_date=today_d,
                status="scheduled",
            ),
            Task(
                user_id=sample_user.id,
                title="Due today in progress",
                reference_number=1006,
                priority=1,
                life_area="personal",
                due_date=today_d,
                status="in_progress",
            ),
            Task(
                user_id=sample_user.id,
                title="Done",
                reference_number=1007,
                priority=1,
                life_area="personal",
                due_date=today_d - timedelta(days=1),
                status="done",
                completed_at=datetime.now(UTC),
            ),
            Task(
                user_id=sample_user.id,
                title="Soft deleted",
                reference_number=1008,
                priority=1,
                life_area="personal",
                due_date=today_d - timedelta(days=1),
                status="confirmed",
                deleted_at=datetime.now(UTC),
            ),
        ]
    )
    await db.flush()

    web = await client.get(
        f"/api/planner/day?date={today_d.isoformat()}",
        headers={"Authorization": f"Bearer {create_token(sample_user.id)}"},
    )
    assert web.status_code == 200, web.text
    web_titles = [task["title"] for task in web.json()["unscheduled_tasks"]]

    device_read = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert device_read.status_code == 200, device_read.text
    device_titles = [task["title"] for task in device_read.json()["tasks"]]

    assert web_titles == device_titles
    assert web_titles == [
        "Unscheduled confirmed",
        "Overdue confirmed",
        "Scheduled yesterday",
        "Due today confirmed",
    ]
    # The threshold parity: what is on today's plan, done, or deleted is not owed.
    for excluded in ("Scheduled today", "Due today in progress", "Done", "Soft deleted"):
        assert excluded not in web_titles


# ---------------------------------------------------------------------------
# 3. Device complete — happy path, no Conversation message
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_complete_marks_slot_done_without_conversation_message(
    client, db, sample_user
):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    block = TimeBlock(
        user_id=sample_user.id,
        title="Write the memo",
        block_type="focus",
        source="manual",
        starts_at=datetime.now(UTC),
        ends_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(block)
    await db.flush()

    res = await client.post(
        f"/api/planner/device/slots/{block.id}/complete", headers=_headers(device, secret)
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["slot"]["id"] == block.id
    assert body["slot"]["status"] == "done"
    assert body["done_today"] == 1
    assert body["planned_today"] == 1

    await db.refresh(block)
    assert block.status == "done"

    # Completing via the device writes no Conversation turn/message.
    from app.domains.conversation.models import Conversation, Message

    conversations = (await db.execute(select(Conversation))).scalars().all()
    assert conversations == []
    messages = (await db.execute(select(Message))).scalars().all()
    assert messages == []


# ---------------------------------------------------------------------------
# 4. Device complete — scoping and conflict
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_complete_is_owner_scoped_and_rejects_second_complete(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    other = User(email="complete-other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_secret = "other-secret"  # pragma: allowlist secret
    other_device = await _device_for(db, other, other_secret, name="Other phone")

    block = TimeBlock(
        user_id=sample_user.id,
        title="Focus",
        block_type="focus",
        source="manual",
        starts_at=datetime.now(UTC),
        ends_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(block)
    await db.flush()

    # Another user's device cannot complete it.
    blocked = await client.post(
        f"/api/planner/device/slots/{block.id}/complete",
        headers=_headers(other_device, other_secret),
    )
    assert blocked.status_code == 404

    # The owner can, once.
    ok = await client.post(
        f"/api/planner/device/slots/{block.id}/complete", headers=_headers(device, secret)
    )
    assert ok.status_code == 200, ok.text

    again = await client.post(
        f"/api/planner/device/slots/{block.id}/complete", headers=_headers(device, secret)
    )
    assert again.status_code == 409


# ---------------------------------------------------------------------------
# 5. Device task creation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_create_task_creates_for_device_user(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    today_d = await user_today(db, sample_user.id)
    res = await client.post(
        "/api/planner/device/tasks",
        headers=_headers(device, secret),
        json={
            "title": "Buy milk",
            "life_area": "personal",
            "due_date": today_d.isoformat(),
            "estimated_minutes": 15,
            "effort_category": "errand",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["title"] == "Buy milk"
    assert body["life_area"] == "personal"
    assert body["due_date"] == today_d.isoformat()
    assert body["status"] == "confirmed"

    task = await db.scalar(select(Task).where(Task.id == body["id"]))
    assert task is not None
    assert task.user_id == sample_user.id

    # The new task shows up in the device tasks read.
    listing = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert [t["title"] for t in listing.json()["tasks"]] == ["Buy milk"]


@pytest.mark.asyncio
async def test_device_create_task_uses_the_create_seam_defaults_and_effects(
    client, db, sample_user
):
    """The device route goes through the tasks create dispatcher: it gets the
    dispatcher's status default, declares the ``tasks`` Effect, and writes no
    audit row (``record_audit=False``)."""
    from app.domains.audit.models import AiAuditLog

    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    res = await client.post(
        "/api/planner/device/tasks",
        headers=_headers(device, secret),
        json={"title": "Walk the dog"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["status"] == "confirmed"

    effects = res.headers.get("x-data-effects", "").split(",")
    assert "tasks" in effects

    audits = (
        (await db.execute(select(AiAuditLog).where(AiAuditLog.action_type == "task_action:create")))
        .scalars()
        .all()
    )
    assert list(audits) == []


# ---------------------------------------------------------------------------
# 6. Auth — all routes reject a missing/invalid device token
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_routes_require_a_valid_token(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    await _device_for(db, sample_user, secret)

    no_auth = [
        await client.get("/api/planner/device/tasks"),
        await client.post("/api/planner/device/tasks", json={"title": "x"}),
        await client.post("/api/planner/device/slots/whatever/complete"),
        await client.post("/api/planner/device/quota/whatever/log", json={}),
    ]
    assert all(r.status_code in (401, 403) for r in no_auth), [r.status_code for r in no_auth]

    bad_token = [
        await client.get(
            "/api/planner/device/tasks", headers={"Authorization": "Bearer not-a-real-token"}
        ),
        await client.post(
            "/api/planner/device/tasks",
            headers={"Authorization": "Bearer not-a-real-token"},
            json={"title": "x"},
        ),
        await client.post(
            "/api/planner/device/slots/whatever/complete",
            headers={"Authorization": "Bearer not-a-real-token"},
        ),
        await client.post(
            "/api/planner/device/quota/whatever/log",
            headers={"Authorization": "Bearer not-a-real-token"},
            json={},
        ),
    ]
    assert all(r.status_code == 401 for r in bad_token), [r.status_code for r in bad_token]


# ---------------------------------------------------------------------------
# 7. Quota cards + device log (#279)
# ---------------------------------------------------------------------------

QUOTA_CARD_FIELDS = {
    "series_id",
    "title",
    "goal_id",
    "period",
    "period_start",
    "period_end",
    "target_count",
    "done_count",
    "remaining",
    "met",
    "cadence_label",
    "progress_label",
}


@pytest.mark.asyncio
async def test_device_tasks_envelope_carries_the_unmet_quota_card(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    today_d = await user_today(db, sample_user.id)
    series = await _quota_series(db, sample_user.id, target=3)
    await _quota_completion(db, sample_user.id, series, today_d)

    res = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["tasks"] == []
    [card] = payload["quotas"]

    week_start = today_d - timedelta(days=today_d.weekday())
    assert set(card) == QUOTA_CARD_FIELDS
    assert card["series_id"] == series.id
    assert card["title"] == "Work out"
    assert card["goal_id"] is None
    assert card["period"] == "week"
    assert card["period_start"] == week_start.isoformat()
    assert card["period_end"] == (week_start + timedelta(days=7)).isoformat()
    assert card["target_count"] == 3
    assert card["done_count"] == 1
    assert card["remaining"] == 2
    assert card["met"] is False
    assert card["cadence_label"] == "3 times a week"
    assert card["progress_label"] == "1 of 3 this week · 2 left"


@pytest.mark.asyncio
async def test_device_tasks_hides_a_met_quota_card(client, db, sample_user):
    """Today is actionable: a met quota leaves the surface, like on the board."""
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    today_d = await user_today(db, sample_user.id)
    series = await _quota_series(db, sample_user.id, target=1)
    await _quota_completion(db, sample_user.id, series, today_d, target=1)

    res = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert res.status_code == 200, res.text
    assert res.json()["quotas"] == []


@pytest.mark.asyncio
async def test_device_quota_cards_are_owner_scoped(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    other = User(email="quota-other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _quota_series(db, other.id, target=3, title="Someone else's run")

    res = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert res.status_code == 200, res.text
    assert res.json()["quotas"] == []


@pytest.mark.asyncio
async def test_device_log_creates_one_done_completion_and_returns_the_card(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)
    series = await _quota_series(db, sample_user.id, target=3)
    today_d = await user_today(db, sample_user.id)

    res = await client.post(
        f"/api/planner/device/quota/{series.id}/log",
        headers=_headers(device, secret),
        json={},
    )
    assert res.status_code == 200, res.text
    card = res.json()
    assert card["series_id"] == series.id
    assert card["target_count"] == 3
    assert card["done_count"] == 1
    assert card["remaining"] == 2
    assert card["met"] is False
    assert card["progress_label"] == "1 of 3 this week · 2 left"

    # The log IS the row: exactly one ordinary done task on the user-local today,
    # carrying the series link and the target snapshot.
    rows = (await db.execute(select(Task).where(Task.series_id == series.id))).scalars().all()
    assert len(rows) == 1
    task = rows[0]
    assert task.user_id == sample_user.id
    assert task.status == "done"
    assert task.scheduled_date == today_d
    assert task.quota_target == 3
    assert task.completed_at is not None
    assert task.series_id == series.id

    # Device writes stay out of the Conversation transcript.
    from app.domains.conversation.models import Conversation, Message

    assert (await db.execute(select(Conversation))).scalars().all() == []
    assert (await db.execute(select(Message))).scalars().all() == []

    # And the next read shows the updated card.
    listing = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    [listed] = listing.json()["quotas"]
    assert listed["done_count"] == 1
    assert listed["progress_label"] == "1 of 3 this week · 2 left"


@pytest.mark.asyncio
async def test_device_log_counts_a_second_same_day_session(client, db, sample_user):
    """Android parity: a second log is a counted session, not a conflict (#310)."""
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)
    series = await _quota_series(db, sample_user.id, target=3)

    first = await client.post(
        f"/api/planner/device/quota/{series.id}/log",
        headers=_headers(device, secret),
        json={},
    )
    assert first.status_code == 200, first.text

    second = await client.post(
        f"/api/planner/device/quota/{series.id}/log",
        headers=_headers(device, secret),
        json={},
    )
    assert second.status_code == 200, second.text
    assert second.json()["done_count"] == 2

    rows = (await db.execute(select(Task).where(Task.series_id == series.id))).scalars().all()
    assert len(rows) == 1
    assert rows[0].quota_count == 2


@pytest.mark.asyncio
async def test_device_log_rejects_a_date_set_series(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)
    today_d = await user_today(db, sample_user.id)
    date_set = TaskSeries(
        user_id=sample_user.id,
        title="Daily read",
        freq="daily",
        interval=1,
        start_date=today_d,
    )
    db.add(date_set)
    await db.flush()

    res = await client.post(
        f"/api/planner/device/quota/{date_set.id}/log",
        headers=_headers(device, secret),
        json={},
    )
    assert res.status_code == 400, res.text


@pytest.mark.asyncio
async def test_device_log_is_owner_scoped_and_404s_unknown_series(client, db, sample_user):
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)

    other = User(email="quota-log-other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign = await _quota_series(db, other.id, target=3)

    unknown = await client.post(
        "/api/planner/device/quota/does-not-exist/log",
        headers=_headers(device, secret),
        json={},
    )
    assert unknown.status_code == 404, unknown.text

    foreign_res = await client.post(
        f"/api/planner/device/quota/{foreign.id}/log",
        headers=_headers(device, secret),
        json={},
    )
    assert foreign_res.status_code == 404, foreign_res.text
    # The scoping failure wrote nothing.
    assert (
        await db.execute(select(Task).where(Task.series_id == foreign.id))
    ).scalars().all() == []


@pytest.mark.asyncio
async def test_device_log_returns_the_just_met_card_then_hides_it_from_today(
    client, db, sample_user
):
    """The log response includes the met state; the Today read then drops the card."""
    secret = "secret"  # pragma: allowlist secret
    device = await _device_for(db, sample_user, secret)
    today_d = await user_today(db, sample_user.id)
    week_start = today_d - timedelta(days=today_d.weekday())
    # The pre-logged completions must sit in this week without colliding with
    # today's log slot; on a Monday that leaves no earlier day, so target 1.
    prior_days = [week_start] if week_start < today_d else []
    target = len(prior_days) + 1
    series = await _quota_series(db, sample_user.id, target=target)
    for day in prior_days:
        await _quota_completion(db, sample_user.id, series, day, target=target)

    res = await client.post(
        f"/api/planner/device/quota/{series.id}/log",
        headers=_headers(device, secret),
        json={},
    )
    assert res.status_code == 200, res.text
    card = res.json()
    assert card["done_count"] == target
    assert card["remaining"] == 0
    assert card["met"] is True
    assert card["progress_label"] == f"{target} of {target} this week"

    # Today is actionable: a met quota is absent from the next read.
    listing = await client.get("/api/planner/device/tasks", headers=_headers(device, secret))
    assert listing.status_code == 200, listing.text
    assert listing.json()["quotas"] == []
