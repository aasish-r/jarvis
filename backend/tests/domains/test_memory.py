"""Tests for the memory domain (#290 T1): CRUD, effects, scoping and the clock.

The HTTP surface is exercised end-to-end through the app; the derived
``next_occurrence`` and scoped loading (Everywhere, domain rows, search; #552) are
unit-tested directly against the service, with fixed Mondays/Tuesdays and real DST transitions so the date math is
pinned rather than dependent on when the suite runs.
"""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.domains.memory import service
from app.domains.memory.models import Memory

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret

KOLKATA = ZoneInfo("Asia/Kolkata")
NEW_YORK = ZoneInfo("America/New_York")

# 2026-10-26 is a Monday; the schedule in these tests recurs Tuesday and Friday.
MONDAY = datetime(2026, 10, 26, 8, 0, tzinfo=KOLKATA)
TUESDAY = datetime(2026, 10, 27, 9, 0, tzinfo=KOLKATA)


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "memory@example.com", "password": _TEST_PASSWORD, "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


def _maid_schedule() -> dict:
    return {"weekdays": [1, 4], "time": "10:00", "duration_minutes": 60}


async def _create(client, headers, **payload):
    res = await client.post("/api/memories", headers=headers, json=payload)
    assert res.status_code == 200, res.text
    return res.json()


# --- HTTP surface -----------------------------------------------------------


async def test_create_memory_returns_the_row_and_declares_the_memory_effect(client, auth_and_user):
    headers, _ = auth_and_user

    res = await client.post(
        "/api/memories",
        headers=headers,
        json={
            "text": "  The maid comes Tuesdays and Fridays around 10. ",
            "category": "schedule",
            "schedule": _maid_schedule(),
        },
    )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["text"] == "The maid comes Tuesdays and Fridays around 10."
    assert body["category"] == "schedule"
    assert body["source"] == "user_stated"
    assert body["status"] == "active"
    assert body["schedule"]["weekdays"] == [1, 4]
    assert res.headers.get("x-data-effects") == "memory"

    occurrence = datetime.fromisoformat(body["next_occurrence"])
    assert occurrence.tzinfo is not None
    assert occurrence.weekday() in (1, 4)
    assert (occurrence.hour, occurrence.minute) == (10, 0)


async def test_list_memories_returns_envelope_enabled_and_derived_next(client, auth_and_user):
    headers, _ = auth_and_user
    await _create(client, headers, text="The maid comes Tuesdays", schedule=_maid_schedule())
    await _create(client, headers, text="I hate morning meetings")

    res = await client.get("/api/memories", headers=headers)

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == 2
    assert body["enabled"] is True
    by_text = {row["text"]: row for row in body["memories"]}
    assert by_text["I hate morning meetings"]["next_occurrence"] is None
    assert by_text["The maid comes Tuesdays"]["next_occurrence"] is not None
    assert (
        datetime.fromisoformat(by_text["The maid comes Tuesdays"]["next_occurrence"]).tzinfo
        is not None
    )


async def test_create_memory_validates_input(client, auth_and_user):
    headers, _ = auth_and_user
    bad_payloads = [
        {"text": ""},
        {"text": "x" * 501},
        {"text": "A fact", "category": "bogus"},
        {"text": "A fact", "schedule": {"weekdays": [7], "time": "10:00"}},
        {"text": "A fact", "schedule": {"weekdays": [1], "time": "25:00"}},
        {"text": "A fact", "schedule": {"weekdays": [], "time": "10:00"}},
        {"text": "A fact", "unexpected": True},
    ]
    for payload in bad_payloads:
        res = await client.post("/api/memories", headers=headers, json=payload)
        assert res.status_code == 422, (payload, res.text)


async def test_patch_edits_fields_and_can_clear_the_schedule(client, auth_and_user):
    headers, _ = auth_and_user
    created = await _create(
        client,
        headers,
        text="The maid comes Tuesdays",
        category="schedule",
        schedule=_maid_schedule(),
    )

    res = await client.patch(
        f"/api/memories/{created['id']}",
        headers=headers,
        json={"text": "The maid comes Tuesdays and Fridays", "category": "person"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["text"] == "The maid comes Tuesdays and Fridays"
    assert res.json()["category"] == "person"
    assert res.json()["next_occurrence"] is not None
    assert res.headers.get("x-data-effects") == "memory"

    cleared = await client.patch(
        f"/api/memories/{created['id']}",
        headers=headers,
        json={"schedule": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["schedule"] is None
    assert cleared.json()["next_occurrence"] is None

    rejected = await client.patch(
        f"/api/memories/{created['id']}", headers=headers, json={"status": "forgotten"}
    )
    assert rejected.status_code == 422


async def test_forget_hides_restore_reveals_and_both_declare_the_effect(client, auth_and_user):
    headers, _ = auth_and_user
    created = await _create(
        client, headers, text="The maid comes Tuesdays", schedule=_maid_schedule()
    )

    forgotten = await client.delete(f"/api/memories/{created['id']}", headers=headers)
    assert forgotten.status_code == 200, forgotten.text
    assert forgotten.json()["status"] == "forgotten"
    assert forgotten.json()["next_occurrence"] is None
    assert forgotten.headers.get("x-data-effects") == "memory"

    active = await client.get("/api/memories", headers=headers)
    assert active.json()["memories"] == []
    every = await client.get("/api/memories?status=all", headers=headers)
    assert [row["id"] for row in every.json()["memories"]] == [created["id"]]
    assert every.json()["memories"][0]["status"] == "forgotten"
    forgotten_only = await client.get("/api/memories?status=forgotten", headers=headers)
    assert [row["id"] for row in forgotten_only.json()["memories"]] == [created["id"]]

    restored = await client.post(f"/api/memories/{created['id']}/restore", headers=headers)
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "active"
    assert restored.json()["next_occurrence"] is not None
    assert restored.headers.get("x-data-effects") == "memory"
    assert len((await client.get("/api/memories", headers=headers)).json()["memories"]) == 1


async def test_clear_all_forgets_every_active_fact(client, auth_and_user):
    headers, _ = auth_and_user
    await _create(client, headers, text="Fact one")
    await _create(client, headers, text="Fact two")

    res = await client.delete("/api/memories", headers=headers)

    assert res.status_code == 200, res.text
    assert res.json() == {"ok": True, "forgotten": 2}
    assert res.headers.get("x-data-effects") == "memory"
    assert (await client.get("/api/memories", headers=headers)).json()["total"] == 0
    every = await client.get("/api/memories?status=all", headers=headers)
    assert every.json()["total"] == 2


async def test_memories_are_owner_scoped(client):
    first = await client.post(
        "/api/auth/register",
        json={"email": "m1@example.com", "password": "p", "name": "M1"},
    )
    second = await client.post(
        "/api/auth/register",
        json={"email": "m2@example.com", "password": "p", "name": "M2"},
    )
    h1 = {"Authorization": f"Bearer {first.json()['token']}"}
    h2 = {"Authorization": f"Bearer {second.json()['token']}"}

    created = await _create(client, h1, text="The maid comes Tuesdays")
    assert (await client.get("/api/memories", headers=h2)).json()["total"] == 0
    assert (await client.get(f"/api/memories/{created['id']}", headers=h2)).status_code == 404
    assert (
        await client.patch(f"/api/memories/{created['id']}", headers=h2, json={"text": "stolen"})
    ).status_code == 404
    assert (await client.delete(f"/api/memories/{created['id']}", headers=h2)).status_code == 404
    assert (
        await client.post(f"/api/memories/{created['id']}/restore", headers=h2)
    ).status_code == 404
    assert (await client.delete("/api/memories", headers=h2)).json()["forgotten"] == 0
    assert (await client.get("/api/memories", headers=h1)).json()["total"] == 1


async def test_get_unknown_memory_is_404(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.get("/api/memories/does-not-exist", headers=headers)
    assert res.status_code == 404


# --- Idempotent remember and provenance -------------------------------------


async def test_remember_is_idempotent_on_normalized_text(db, sample_user):
    first = await service.remember(
        db,
        sample_user.id,
        {"text": "The maid comes Tuesdays", "category": "schedule", "schedule": _maid_schedule()},
    )
    second = await service.remember(db, sample_user.id, {"text": "the   MAID comes  tuesdays"})

    memories = await service.list_memories(db, sample_user.id)
    assert len(memories) == 1
    assert second.id == first.id
    # The latest wording wins, and absent keys keep their stored value.
    assert second.text == "the MAID comes tuesdays"
    assert second.schedule == _maid_schedule()


async def test_remember_records_source_message_provenance(db, sample_user):
    memory = await service.remember(
        db,
        sample_user.id,
        {"text": "Amma's birthday is 14 Nov", "category": "person"},
        source_message_id="message-1",
    )

    assert memory.source == "user_stated"
    assert memory.source_message_id == "message-1"


# --- next_occurrence: the weekly clock and DST ------------------------------


def test_next_occurrence_weekly_boundaries():
    schedule = {"weekdays": [1, 4], "time": "10:00"}

    # Asking Monday resolves to Tuesday.
    assert service.next_occurrence(schedule, MONDAY, KOLKATA) == datetime(
        2026, 10, 27, 10, 0, tzinfo=KOLKATA
    )
    # Asking Tuesday 09:00 resolves to that same Tuesday 10:00.
    tuesday_nine = datetime(2026, 10, 27, 9, 0, tzinfo=KOLKATA)
    assert service.next_occurrence(schedule, tuesday_nine, KOLKATA) == datetime(
        2026, 10, 27, 10, 0, tzinfo=KOLKATA
    )
    # Asking Tuesday 11:00 (she already came) resolves to Friday.
    tuesday_eleven = datetime(2026, 10, 27, 11, 0, tzinfo=KOLKATA)
    assert service.next_occurrence(schedule, tuesday_eleven, KOLKATA) == datetime(
        2026, 10, 30, 10, 0, tzinfo=KOLKATA
    )
    # Exactly at the occurrence is "at or after": it still counts.
    at_ten = datetime(2026, 10, 27, 10, 0, tzinfo=KOLKATA)
    assert service.next_occurrence(schedule, at_ten, KOLKATA) == at_ten


def test_next_occurrence_returns_an_aware_local_instant():
    result = service.next_occurrence({"weekdays": [1], "time": "10:00"}, MONDAY, KOLKATA)

    assert result is not None
    assert result.tzinfo is not None
    assert result.utcoffset() == timedelta(hours=5, minutes=30)
    assert result.astimezone(UTC) == datetime(2026, 10, 27, 4, 30, tzinfo=UTC)


def test_next_occurrence_ignores_invalid_schedules():
    now = MONDAY
    for schedule in (
        None,
        {},
        {"weekdays": [], "time": "10:00"},
        {"weekdays": [7], "time": "10:00"},
        {"weekdays": [1], "time": "25:00"},
        {"weekdays": [1], "time": "10:00", "duration_minutes": "soon"},
    ):
        assert service.next_occurrence(schedule, now, KOLKATA) is None


def test_next_occurrence_crosses_a_spring_forward_gap():
    # New York jumps 02:00 -> 03:00 EST -> EDT on Sunday 2026-03-08 (07:00 UTC).
    now = datetime(2026, 3, 8, 0, 0, tzinfo=NEW_YORK)
    schedule = {"weekdays": [6], "time": "02:30"}

    result = service.next_occurrence(schedule, now, NEW_YORK)

    # 02:30 does not exist that day: the occurrence is the transition instant.
    assert result is not None
    assert result.astimezone(UTC) == datetime(2026, 3, 8, 7, 0, tzinfo=UTC)
    assert result.utcoffset() == timedelta(hours=-4)
    assert service.format_next_occurrence(result) == "Sun 8 Mar, 03:00"


def test_next_occurrence_crosses_a_fall_back_ambiguity():
    # New York repeats 01:00-02:00 on Sunday 2026-11-01 (06:00 UTC fall back).
    schedule = {"weekdays": [6], "time": "01:30"}
    first = datetime(2026, 11, 1, 0, 30, tzinfo=NEW_YORK)

    first_occurrence = service.next_occurrence(schedule, first, NEW_YORK)
    assert first_occurrence is not None
    assert first_occurrence.astimezone(UTC) == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    assert first_occurrence.utcoffset() == timedelta(hours=-4)

    # Between the two 01:30s, the second one (standard time) is the next occurrence.
    between = datetime(2026, 11, 1, 1, 45, tzinfo=NEW_YORK, fold=0)
    second_occurrence = service.next_occurrence(schedule, between, NEW_YORK)
    assert second_occurrence is not None
    assert second_occurrence.astimezone(UTC) == datetime(2026, 11, 1, 6, 30, tzinfo=UTC)
    assert second_occurrence.utcoffset() == timedelta(hours=-5)


def test_next_occurrence_keeps_the_local_hour_across_a_transition():
    # Saturday before the spring-forward day; Sunday 10:00 is already EDT.
    now = datetime(2026, 3, 7, 12, 0, tzinfo=NEW_YORK)
    result = service.next_occurrence({"weekdays": [6], "time": "10:00"}, now, NEW_YORK)

    assert result is not None
    assert (result.astimezone(NEW_YORK).hour, result.astimezone(NEW_YORK).minute) == (10, 0)
    assert result.astimezone(UTC) == datetime(2026, 3, 8, 14, 0, tzinfo=UTC)


# --- Scoped loading (#552, ADR-0060) -----------------------------------------


def _memory(
    user_id: str,
    text: str,
    *,
    schedule=None,
    updated_at=None,
    category=None,
    domain=None,
    kind=None,
) -> Memory:
    extra = {}
    if domain is not None:
        extra["domain"] = domain
    if kind is not None:
        extra["kind"] = kind
    return Memory(
        user_id=user_id,
        text=text,
        category=category or ("schedule" if schedule else "other"),
        schedule=schedule,
        source="user_stated",
        created_at=updated_at,
        updated_at=updated_at,
        **extra,
    )


async def test_rows_without_a_domain_take_it_from_their_category(db, sample_user):
    rows = [
        _memory(sample_user.id, "money", category="money"),
        _memory(sample_user.id, "schedule", schedule=_maid_schedule()),
        _memory(sample_user.id, "person", category="person"),
        _memory(sample_user.id, "pref", category="preference"),
    ]
    db.add_all(rows)
    await db.flush()

    assert [(row.domain, row.kind) for row in rows] == [
        ("money", "fact"),
        ("planning", "fact"),
        ("looked_up", "fact"),
        ("looked_up", "preference"),
    ]


async def test_everywhere_rows_are_active_non_private_oldest_first_and_capped(db, sample_user):
    base = datetime(2026, 10, 1, 12, 0)
    db.add_all(
        [
            _memory(
                sample_user.id,
                f"everywhere {index}",
                domain="everywhere",
                updated_at=base + timedelta(hours=index),
            )
            for index in range(service.EVERYWHERE_LIMIT + 2)
        ]
    )
    db.add(_memory(sample_user.id, "planning", domain="planning"))
    await db.flush()

    rows = await service.everywhere_memories(db, sample_user.id)

    assert [row.text for row in rows] == [
        f"everywhere {index}" for index in range(service.EVERYWHERE_LIMIT)
    ]


async def test_domain_rows_leave_out_forgotten_rows_and_other_domains(db, sample_user):
    rule = await service.remember(
        db,
        sample_user.id,
        {"text": "No meetings before 10", "domain": "planning", "kind": "rule"},
    )
    gone = await service.remember(db, sample_user.id, {"text": "Old rule", "domain": "planning"})
    await service.forget_memory(db, gone)
    await service.remember(db, sample_user.id, {"text": "Gifts double", "domain": "money"})

    rows = await service.domain_memories(db, sample_user.id, "planning")

    assert [row.id for row in rows] == [rule.id]
    with pytest.raises(ValueError, match="unknown memory domain"):
        await service.domain_memories(db, sample_user.id, "bogus")


async def test_search_is_a_plain_word_search_over_active_non_private_rows(db, sample_user):
    from app.domains.memory import private

    passport = await service.remember(
        db, sample_user.id, {"text": "My passport expires in March 2031"}
    )
    quoted = await service.remember(
        db,
        sample_user.id,
        {"text": "Locker code is with mum", "source_quote": "the passport locker code"},
    )
    gone = await service.remember(db, sample_user.id, {"text": "Old passport number lost"})
    await service.forget_memory(db, gone)
    await service.remember(db, sample_user.id, {"text": "Arjun is my brother"})
    pan = "ABCDE1234F"  # a fixture PAN  # pragma: allowlist secret
    await private.set_private(db, sample_user.id, "pan", None, pan)

    hits = await service.search_memories(db, sample_user.id, "When does my passport expire?")

    # Two words match the first row ("passport", "expire" in "expires"), one the second.
    assert [hit.id for hit in hits] == [passport.id, quoted.id]
    assert await service.search_memories(db, sample_user.id, "the and my") == []
    assert await service.search_memories(db, sample_user.id, "PAN") == []


async def test_remember_takes_domain_kind_and_quote(db, sample_user):
    memory = await service.remember(
        db,
        sample_user.id,
        {
            "text": "No meetings before 10",
            "domain": "planning",
            "kind": "rule",
            "source_quote": "  I don't take   meetings before 10 ",
            "schedule": {"weekdays": [0, 1, 2, 3, 4]},
        },
    )

    assert (memory.domain, memory.kind) == ("planning", "rule")
    assert memory.source_quote == "I don't take meetings before 10"
    assert memory.schedule == {"weekdays": [0, 1, 2, 3, 4]}
    with pytest.raises(ValueError, match="unknown memory kind"):
        await service.remember(db, sample_user.id, {"text": "x", "kind": "private"})


async def test_a_preference_goes_everywhere_while_there_is_room(db, sample_user):
    for index in range(service.EVERYWHERE_LIMIT):
        memory = await service.remember(
            db, sample_user.id, {"text": f"Preference {index}", "category": "preference"}
        )
        assert memory.domain == "everywhere"

    overflow = await service.remember(
        db, sample_user.id, {"text": "One more preference", "category": "preference"}
    )

    assert overflow.domain == "looked_up"


async def test_a_ninth_everywhere_memory_is_refused_with_the_current_eight(db, sample_user):
    eight = [
        await service.remember(db, sample_user.id, {"text": f"Fact {i}", "domain": "everywhere"})
        for i in range(service.EVERYWHERE_LIMIT)
    ]

    with pytest.raises(service.EverywhereFull) as refused:
        await service.remember(db, sample_user.id, {"text": "Ninth", "domain": "everywhere"})

    assert {memory.id for memory in refused.value.current} == {memory.id for memory in eight}
    listed = await service.list_memories(db, sample_user.id)
    assert "Ninth" not in {memory.text for memory in listed}
    # Re-telling one of the eight is not a ninth.
    again = await service.remember(db, sample_user.id, {"text": "fact 0", "domain": "everywhere"})
    assert again.id == eight[0].id


async def test_update_moves_a_memory_and_respects_the_cap(db, sample_user):
    for i in range(service.EVERYWHERE_LIMIT):
        await service.remember(db, sample_user.id, {"text": f"Fact {i}", "domain": "everywhere"})
    rule = await service.remember(db, sample_user.id, {"text": "Rule", "domain": "planning"})

    with pytest.raises(service.EverywhereFull):
        await service.update_memory(db, rule, {"domain": "everywhere"})

    moved = await service.update_memory(db, rule, {"domain": "health", "kind": "lesson"})
    assert (moved.domain, moved.kind) == ("health", "lesson")


def test_describe_schedule_is_clock_free():
    assert service.describe_schedule({"weekdays": [0, 1, 2, 3, 4]}) == "Mon–Fri"
    assert service.describe_schedule({"weekdays": [1, 4], "time": "10:00"}) == "Tue, Fri at 10:00"
    assert service.describe_schedule({"weekdays": list(range(7))}) == "every day"
    assert service.describe_schedule(None) is None
    assert service.describe_schedule({"weekdays": [9]}) is None


async def test_rest_create_list_and_patch_carry_domain_kind_and_quote(client, auth_and_user):
    headers, _ = auth_and_user

    created = await _create(
        client,
        headers,
        text="No meetings before 10",
        domain="planning",
        kind="rule",
        source_quote="I don't take meetings before 10",
        schedule={"weekdays": [0, 1, 2, 3, 4]},
    )
    assert (created["domain"], created["kind"]) == ("planning", "rule")
    assert created["source_quote"] == "I don't take meetings before 10"
    assert created["schedule"] == {"weekdays": [0, 1, 2, 3, 4]}
    assert created["next_occurrence"] is None

    patched = await client.patch(
        f"/api/memories/{created['id']}", headers=headers, json={"domain": "everywhere"}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["domain"] == "everywhere"

    listed = (await client.get("/api/memories", headers=headers)).json()["memories"]
    assert [(row["domain"], row["kind"]) for row in listed] == [("everywhere", "rule")]

    bad = await client.patch(
        f"/api/memories/{created['id']}", headers=headers, json={"kind": "private"}
    )
    assert bad.status_code == 422


async def test_rest_patch_into_a_full_everywhere_is_refused(client, auth_and_user):
    headers, _ = auth_and_user
    for i in range(service.EVERYWHERE_LIMIT):
        await _create(client, headers, text=f"Fact {i}", domain="everywhere")
    rule = await _create(client, headers, text="A rule", domain="planning")

    res = await client.patch(
        f"/api/memories/{rule['id']}", headers=headers, json={"domain": "everywhere"}
    )

    assert res.status_code == 400
    assert "Everywhere already holds 8" in res.json()["detail"]


async def test_rest_create_into_a_full_everywhere_is_refused(client, auth_and_user):
    headers, _ = auth_and_user
    for i in range(service.EVERYWHERE_LIMIT):
        await _create(client, headers, text=f"Fact {i}", domain="everywhere")

    res = await client.post(
        "/api/memories", headers=headers, json={"text": "A ninth", "domain": "everywhere"}
    )

    assert res.status_code == 400
    assert "Everywhere already holds 8" in res.json()["detail"]
    listed = (await client.get("/api/memories", headers=headers)).json()["memories"]
    assert len(listed) == service.EVERYWHERE_LIMIT


# --- Effects at the service seam -------------------------------------------


async def test_every_write_emits_the_memory_effect(db, sample_user):
    from app.core.effects import begin_effects, current_effects

    begin_effects()
    memory = await service.remember(db, sample_user.id, {"text": "A fact"})
    assert current_effects() == ["memory"]

    begin_effects()
    await service.update_memory(db, memory, {"text": "A better fact"})
    assert current_effects() == ["memory"]

    begin_effects()
    await service.forget_memory(db, memory)
    assert current_effects() == ["memory"]

    begin_effects()
    await service.restore_memory(db, memory)
    assert current_effects() == ["memory"]

    begin_effects()
    forgotten = await service.clear_memories(db, sample_user.id)
    assert forgotten == 1
    assert current_effects() == ["memory"]


# --- User settings toggle (read side lives in T1) --------------------------


async def test_memory_enabled_defaults_to_true_and_does_not_create_a_settings_row(db, sample_user):
    from app.domains.settings.models import UserSettings

    enabled = await service.get_memory_enabled_for_user(db, sample_user.id)

    assert enabled is True
    rows = (await db.execute(select(UserSettings))).scalars().all()
    assert rows == []


# --- Private facts in What Jarvis knows (#543 T3) ----------------------------

_PAN = "ABCDE1234F"  # a fixture PAN  # pragma: allowlist secret


async def _put_private(client, headers, **payload):
    return await client.put("/api/memories/private", headers=headers, json=payload)


async def test_put_private_sets_a_fact_and_the_list_shows_it_hidden(client, auth_and_user):
    headers, user_id = auth_and_user

    res = await _put_private(client, headers, field="pan", value=_PAN.lower())

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["category"] == "private"
    assert body["text"] == "PAN"
    assert body["private"] == {"field": "pan", "scope": None, "scope_label": "PAN", "set": True}
    assert _PAN not in res.text and _PAN.lower() not in res.text

    listed = await client.get("/api/memories", headers=headers)
    assert listed.status_code == 200
    rows = [row for row in listed.json()["memories"] if row["category"] == "private"]
    assert [row["private"]["field"] for row in rows] == ["pan"]
    assert rows[0]["private"]["set"] is True
    assert _PAN not in listed.text and _PAN.lower() not in listed.text
    assert "value" not in rows[0] and "value_encrypted" not in rows[0]


async def test_put_private_replaces_the_active_fact_and_restore_undoes_it(
    client, db, auth_and_user
):
    from app.domains.memory import private

    headers, user_id = auth_and_user
    first = (await _put_private(client, headers, field="date_of_birth", value="1990-04-07")).json()

    res = await _put_private(client, headers, field="date_of_birth", value="1990-04-08")

    assert res.status_code == 200
    second = res.json()
    assert second["id"] != first["id"]
    active = await client.get("/api/memories", headers=headers)
    ids = [row["id"] for row in active.json()["memories"] if row["category"] == "private"]
    assert ids == [second["id"]]
    assert (await private.private_values(db, user_id)).date_of_birth.day == 8

    # Undo of the replace: restoring the old row forgets the new one.
    restored = await client.post(f"/api/memories/{first['id']}/restore", headers=headers)
    assert restored.status_code == 200
    assert (await private.private_values(db, user_id)).date_of_birth.day == 7
    gone = await client.get(f"/api/memories/{second['id']}", headers=headers)
    assert gone.json()["status"] == "forgotten"


async def test_put_private_scoped_fact_keeps_its_scope(client, auth_and_user):
    headers, _ = auth_and_user

    res = await _put_private(client, headers, field="customer_id", scope="HDFC Bank", value="C42X")

    assert res.status_code == 200
    assert res.json()["private"]["scope"] == "HDFC Bank"
    assert res.json()["private"]["scope_label"] == "HDFC Bank customer ID"
    assert "C42X" not in res.text


async def test_put_private_refusals_name_the_field_never_the_value(client, auth_and_user):
    headers, _ = auth_and_user
    bad = "NOT-A-PAN-SENTINEL"

    invalid = await _put_private(client, headers, field="pan", value=bad)
    assert invalid.status_code == 400
    assert invalid.json()["detail"] == "pan is not valid."
    assert bad not in invalid.text

    too_long = await _put_private(client, headers, field="pan", value=bad * 20)
    assert too_long.status_code == 422
    assert bad not in too_long.text
    assert too_long.json()["detail"][0]["loc"] == ["body", "value"]

    unknown = await _put_private(client, headers, field="password", value=bad)
    assert unknown.status_code == 422
    assert bad not in unknown.text

    unscoped = await _put_private(client, headers, field="card_last4", value="1234")
    assert unscoped.status_code == 400
    assert unscoped.json()["detail"] == "scope is not valid."

    not_json = await client.put(
        "/api/memories/private",
        headers={**headers, "Content-Type": "application/json"},
        content=b"{not json " + bad.encode(),
    )
    assert not_json.status_code == 422
    assert bad not in not_json.text


async def test_put_private_needs_auth(client):
    res = await client.put("/api/memories/private", json={"field": "pan", "value": _PAN})
    assert res.status_code in (401, 403)


async def test_forgetting_a_private_fact_unsets_it_for_the_statement_resolver(
    client, db, auth_and_user
):
    """AC12: the resolver reads ``private_values``; a forgotten fact is not set,
    so the next locked statement that needs it asks for it again."""
    from app.domains.memory import private

    headers, user_id = auth_and_user
    row = (await _put_private(client, headers, field="date_of_birth", value="1990-04-07")).json()
    assert (await private.private_values(db, user_id)).has("date_of_birth")

    forgotten = await client.delete(f"/api/memories/{row['id']}", headers=headers)

    assert forgotten.status_code == 200
    assert forgotten.json()["status"] == "forgotten"
    assert forgotten.json()["private"]["field"] == "date_of_birth"
    assert not (await private.private_values(db, user_id)).has("date_of_birth")
    assert await private.private_state(db, user_id) == []

    # Restore brings it back, like any memory.
    await client.post(f"/api/memories/{row['id']}/restore", headers=headers)
    assert (await private.private_values(db, user_id)).has("date_of_birth")


async def test_a_private_fact_cannot_be_edited_through_patch(client, auth_and_user):
    headers, _ = auth_and_user
    row = (await _put_private(client, headers, field="pan", value=_PAN)).json()

    res = await client.patch(f"/api/memories/{row['id']}", headers=headers, json={"text": "x"})

    assert res.status_code == 400


async def test_private_context_block_says_known_and_decrypts_nothing(db, sample_user, monkeypatch):
    from app.domains.memory import private

    await private.set_private(db, sample_user.id, "date_of_birth", None, "1990-04-07")
    await private.set_private(
        db, sample_user.id, "card_last4", "card-1", "1234", label="HDFC Regalia card"
    )
    await private.set_private(db, sample_user.id, "statement_password", "cas:rta", "pw-xyz")

    def _no_decrypt(*args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("the context block must not decrypt")

    monkeypatch.setattr(private, "decrypt_secret", _no_decrypt)
    block = await service.private_context_block(db, sample_user.id)

    assert block.startswith(service.PRIVATE_CONTEXT_HEADER)
    assert "- Date of birth: known" in block
    assert "- Card's last 4 digits for HDFC Regalia card: known" in block
    assert "- CAS password (CAMS / KFintech): known" in block
    for value in ("1990", "04-07", "1234", "pw-xyz"):
        assert value not in block


async def test_private_context_block_is_empty_without_private_facts(db, sample_user):
    await service.remember(db, sample_user.id, {"text": "Arjun is my brother"})
    assert await service.private_context_block(db, sample_user.id) == ""


@pytest.mark.parametrize(
    ("field", "value", "text"),
    [
        ("pan", "ABCDE1234F", "my pan is abcde 1234 f, ok"),  # pragma: allowlist secret
        ("mobile", "9876543210", "call me on +91 98765-43210 please"),
        ("mobile", "+91 98765 43210", "it's 09876543210"),
        ("date_of_birth", "1990-04-07", "born on 7th April 1990."),
        ("date_of_birth", "1990-04-07", "dob 07/04/1990"),
        ("date_of_birth", "1990-04-07", "April 7, 1990 is my birthday"),
        ("date_of_birth", "1990-04-07", "it's 1990-04-07"),
        ("first_name", "Asha", "My name is ASHA"),
    ],
)
def test_private_value_patterns_mask_the_ways_a_person_types_a_value(field, value, text):
    masked = service.mask_private_text(text, service.private_value_patterns(field, value))

    assert service.PRIVATE_MASK in masked
    for fragment in ("1234", "98765", "1990", "asha", "abcde"):
        assert fragment not in masked.casefold()


def test_private_value_patterns_leave_other_words_alone():
    patterns = service.private_value_patterns("first_name", "Asha")

    assert service.mask_private_text("Ashan is Asha's cousin", patterns) == (
        f"Ashan is {service.PRIVATE_MASK}'s cousin"
    )
    assert service.private_value_patterns("pan", "   ") == []


@pytest.mark.parametrize(
    ("field", "value", "text"),
    [
        ("last_name", "Will", "willow and goodwill"),
        ("first_name", "Asha", "A s h a"),  # no separators inside a name
        ("date_of_birth", "1990-04-07", "the bill was ₹7490"),
        ("date_of_birth", "1990-04-07", "order 7490 shipped"),
        ("date_of_birth", "1990-04-07", "in 1990 and 0704"),
        ("date_of_birth", "1990-04-07", "07/04-1990 mixes separators"),
        ("pan", "ABCDE1234F", "a b c d e 1 2 3 4 f"),  # pragma: allowlist secret
        ("mobile", "9876543210", "98 76 54 32 10 and 98765432101"),
        ("card_last4", "1234", "12345 and 01234"),
    ],
)
def test_private_value_patterns_match_exactly(field, value, text):
    """W1fix item 2: no loose matches (separators inside a value, bare date digits)."""
    assert service.mask_private_text(text, service.private_value_patterns(field, value)) == text


@pytest.mark.parametrize(
    ("field", "value", "text"),
    [
        ("date_of_birth", "1990-04-07", "dob 07041990"),
        ("date_of_birth", "1990-04-07", "dob 19900407"),
        ("date_of_birth", "1990-04-07", "dob 7.4.90"),
        ("last_name", "Will", "I'm WILL."),
        ("pan", "ABCDE1234F", "pan abcde1234f"),  # pragma: allowlist secret
        ("mobile", "9876543210", "+919876543210"),
    ],
)
def test_private_value_patterns_mask_exact_forms(field, value, text):
    masked = service.mask_private_text(text, service.private_value_patterns(field, value))
    assert service.PRIVATE_MASK in masked


async def test_restoring_into_a_full_everywhere_is_refused(client, auth_and_user):
    headers, _ = auth_and_user
    first = await _create(client, headers, text="Fact 0", domain="everywhere")
    for i in range(1, service.EVERYWHERE_LIMIT):
        await _create(client, headers, text=f"Fact {i}", domain="everywhere")
    await client.delete(f"/api/memories/{first['id']}", headers=headers)
    await _create(client, headers, text="A new one", domain="everywhere")

    res = await client.post(f"/api/memories/{first['id']}/restore", headers=headers)

    assert res.status_code == 400
    assert "Everywhere already holds 8" in res.json()["detail"]
    listed = (await client.get("/api/memories", headers=headers)).json()["memories"]
    assert len(listed) == service.EVERYWHERE_LIMIT
