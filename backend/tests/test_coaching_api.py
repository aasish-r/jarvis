"""The shared coaching HTTP surface (#182/#191/#199).

Covers the reads and writes both clients use: the day review, the honest
plan-vs-actual, one disposition (with the reason rule), deferring a check-back,
and the phone's single Today read. The server owns every number; these tests pin
that contract rather than any presentation.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.core.time import day_bounds
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.models import CoachingSignalState
from app.domains.planner.models import TimeBlock
from app.domains.suggestions import coaching as coaching_suggestions

TODAY = datetime.now(UTC).date()


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


def _block(user_id: str, *, status: str = "planned") -> TimeBlock:
    start = datetime.combine(TODAY, datetime.min.time()).replace(hour=9, minute=0)
    return TimeBlock(
        user_id=user_id,
        title="Deep work",
        block_type="focus",
        life_status="work" if False else None,
        life_area="work",
        source="manual",
        starts_at=start,
        ends_at=start + timedelta(minutes=45),
        status=status,
    )


async def _open_commitment(db, user_id: str):
    return await commitments_service.create_commitment(
        db, user_id, what="Run twice this week", due_at=TODAY, today=TODAY
    )


@pytest.mark.asyncio
async def test_day_review_lists_items_and_the_honest_label(client, db, sample_user):
    block = TimeBlock(
        user_id=sample_user.id,
        title="Deep work",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9),
        ends_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9, minute=45),
        status="planned",
    )
    db.add(block)
    await db.flush()

    response = await client.get("/api/coaching/day", headers=_headers(sample_user.id))

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == TODAY.isoformat()
    assert [item["title"] for item in body["items"]] == ["Deep work"]
    assert body["unresolved_count"] == 1
    plan = body["plan_vs_actual"]
    assert plan["planned_minutes"] == 45
    assert plan["away_minutes"] == 0
    assert plan["label"] == "away 0 of 45"
    assert "focused" not in str(body).lower()


@pytest.mark.asyncio
async def test_done_is_one_tap_and_kept_is_reason_free(client, db, sample_user):
    block = TimeBlock(
        user_id=sample_user.id,
        title="Deep work",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9),
        ends_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9, minute=45),
        status="planned",
    )
    db.add(block)
    await db.flush()

    response = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={"ref_type": "time_block", "ref_id": block.id, "outcome": "done"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["item"]["disposition"]["status"] == "done"
    assert body["item"]["disposition"]["reason"] is None
    assert body["next_step"]


@pytest.mark.asyncio
async def test_moved_needs_a_reason_and_accepts_one(client, db, sample_user):
    commitment = await _open_commitment(db, sample_user.id)

    without_reason = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={
            "ref_type": "commitment",
            "ref_id": commitment.id,
            "outcome": "moved",
        },
    )
    assert without_reason.status_code == 400
    assert "reason" in without_reason.json()["detail"]

    with_reason = await client.post(
        "/api/coaching/dispositions",
        headers=_headers(sample_user.id),
        json={
            "ref_type": "commitment",
            "ref_id": commitment.id,
            "outcome": "moved",
            "reason": "capacity",
            "note": "work exploded",
        },
    )
    assert with_reason.status_code == 200
    item = with_reason.json()["item"]
    assert item["disposition"]["status"] == "moved"
    assert item["disposition"]["reason"] == "capacity"
    assert item["disposition"]["note"] == "work exploded"


@pytest.mark.asyncio
async def test_skip_defers_one_day_without_resolving_the_promise(client, db, sample_user):
    commitment = await _open_commitment(db, sample_user.id)
    suggestion = await coaching_suggestions.create_coaching_check_back(
        db, sample_user.id, commitment, today=TODAY
    )
    assert suggestion is not None

    response = await client.post(
        f"/api/coaching/check-backs/{suggestion.id}/skip",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["skipped"] is True
    suppressed = datetime.fromisoformat(body["suppressed_until"])
    # The deferral ends at the user's next local midnight, so compare the instant
    # (which may fall on the previous UTC date) rather than its UTC date.
    expected, _ = await day_bounds(db, sample_user.id, TODAY + timedelta(days=1))
    assert suppressed == expected

    await db.refresh(suggestion)
    assert suggestion.status == "dismissed"
    await db.refresh(commitment)
    assert commitment.status == "open"

    state = (
        await db.execute(
            select(CoachingSignalState).where(
                CoachingSignalState.user_id == sample_user.id,
                CoachingSignalState.kind == "commitment_due",
            )
        )
    ).scalar_one()
    assert state.suppressed_until is not None
    assert state.last_outcome is None  # a skip is not an outcome


@pytest.mark.asyncio
async def test_skip_rejects_another_users_check_back(client, db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()
    commitment = await _open_commitment(db, other.id)
    suggestion = await coaching_suggestions.create_coaching_check_back(
        db, other.id, commitment, today=TODAY
    )
    assert suggestion is not None

    response = await client.post(
        f"/api/coaching/check-backs/{suggestion.id}/skip",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_device_today_returns_the_line_items_and_digest(client, db, sample_user):
    block = TimeBlock(
        user_id=sample_user.id,
        title="Deep work",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9),
        ends_at=datetime.combine(TODAY, datetime.min.time()).replace(hour=9, minute=45),
        status="planned",
    )
    db.add(block)
    await db.flush()

    response = await client.get("/api/coaching/device/today", headers=_headers(sample_user.id))

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == TODAY.isoformat()
    assert body["as_of"]
    assert body["day_line"]["date"] == TODAY.isoformat()
    assert body["day_line"]["zero"] is (body["day_line"]["line"] is None)
    assert [item["title"] for item in body["items"]] == ["Deep work"]
    assert body["digest"]["cap"] == 3


@pytest.mark.asyncio
async def test_device_preferences_are_read_only_and_list_the_methods(client, db, sample_user):
    response = await client.get(
        "/api/coaching/device/preferences", headers=_headers(sample_user.id)
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body["families"]) == {
        "journal",
        "calendar_timetable",
        "activity_health",
        "cycle",
    }
    assert body["families"]["activity_health"] is False
    assert body["push_level"] == 3
    assert [method["key"] for method in body["methods"]] == [
        "anchor_if_then",
        "smallest_step",
        "obstacle_contrast",
        "coping_plan",
        "fresh_start",
    ]
    assert all(method["enabled"] for method in body["methods"])


@pytest.mark.asyncio
async def test_day_line_route_reports_zero_and_segments(client, db, sample_user):
    response = await client.get("/api/coaching/device/today", headers=_headers(sample_user.id))
    body = response.json()
    assert body["day_line"]["zero"] is True
    assert body["day_line"]["segments"] == []
