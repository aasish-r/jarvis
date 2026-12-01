"""Seam 2: the memory Capabilities (#290, T2).

Each Capability's ``run`` is exercised against the real test database, asserting
the domain effect, the View Reference it surfaces, its UndoSpec (and that the
undo chain actually reverses), the visible/hidden exposure split, the paused
setting, and the exact ``memory.list`` payload shape.
"""

import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.trust import run_capability
from app.domains.memory.models import Memory
from app.domains.memory.schemas import MemorySchedule
from app.domains.memory.service import list_memories
from app.domains.settings import service as settings_service

KOLKATA = ZoneInfo("Asia/Kolkata")


def _ctx(db, user, *, message_id: str | None = None) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=date.today(), message_id=message_id)


async def _run(registry, db, user, name: str, params: dict):
    capability = registry.get(name)
    validated = capability.input_schema.model_validate(params)
    return await capability.run(_ctx(db, user), validated)


async def _undo(db, user, result):
    registry = build_default_registry()
    undo_capability = registry.get(result.undo.capability)
    return await run_capability(
        db,
        user_id=user.id,
        conversation_id=None,
        capability=undo_capability,
        params=undo_capability.input_schema.model_validate(result.undo.params),
    )


async def _memory(db, user, text: str, source: str = "user_stated", **fields) -> Memory:
    memory = Memory(user_id=user.id, text=text, source=source, **fields)
    db.add(memory)
    await db.flush()
    return memory


# --- Exposure ---------------------------------------------------------------

VISIBLE_MEMORY_CAPABILITIES = {
    "memory.remember",
    "memory.list",
    "memory.update",
    "memory.forget",
    "memory.search",
}
HIDDEN_MEMORY_CAPABILITIES = {"memory.restore", "memory.clear_all"}


def test_memory_exposure_is_five_visible_and_two_hidden():
    registry = build_default_registry()

    visible = {
        capability.name
        for capability in registry.all()
        if capability.name.startswith("memory.") and not capability.hidden
    }
    hidden = {
        capability.name
        for capability in registry.all()
        if capability.name.startswith("memory.") and capability.hidden
    }

    assert visible == VISIBLE_MEMORY_CAPABILITIES
    assert hidden == HIDDEN_MEMORY_CAPABILITIES
    offered = {definition["function"]["name"] for definition in registry.tool_definitions()}
    assert offered & {name.replace(".", "__") for name in HIDDEN_MEMORY_CAPABILITIES} == set()


def test_memory_capability_scopes():
    registry = build_default_registry()

    assert registry.get("memory.remember").permission_scope is PermissionScope.write
    assert registry.get("memory.list").permission_scope is PermissionScope.read
    assert registry.get("memory.update").permission_scope is PermissionScope.write
    assert registry.get("memory.forget").permission_scope is PermissionScope.write
    assert registry.get("memory.restore").permission_scope is PermissionScope.write
    assert registry.get("memory.clear_all").permission_scope is PermissionScope.destructive


def test_visible_memory_descriptions_never_name_hidden_capabilities():
    registry = build_default_registry()
    hidden_provider_names = {
        capability.tool_name for capability in registry.all() if capability.hidden
    }
    hidden_dotted_names = {capability.name for capability in registry.all() if capability.hidden}
    hidden_names = hidden_provider_names | hidden_dotted_names

    for name in VISIBLE_MEMORY_CAPABILITIES:
        capability = registry.get(name)
        assert not (hidden_names & _tool_names_in(capability.description)), (
            f"{name} description names a hidden tool"
        )
    for tool_name in ("memory__restore", "memory__clear_all", "memory.restore", "memory.clear_all"):
        for capability in registry.tool_definitions():
            assert tool_name not in capability["function"]["description"]


def _tool_names_in(text: str) -> set[str]:
    provider = set(re.findall(r"[a-z][a-z0-9_]*__[a-z][a-z0-9_]*", text))
    dotted = set(re.findall(r"memory\.(?:restore|clear_all)", text))
    return provider | dotted


# --- memory.list ------------------------------------------------------------


async def test_list_memories_renders_the_view_and_returns_the_same_payload(db, sample_user):
    await _memory(db, sample_user, "The maid comes Tuesdays", category="schedule")
    registry = build_default_registry()

    result = await _run(registry, db, sample_user, "memory.list", {})

    assert len(result.views) == 1
    assert result.views[0].component_id == "memory.list"
    assert result.views[0].title == "What Jarvis knows"
    assert result.views[0].params == result.output
    payload = result.output
    assert set(payload) == {"groups", "total", "enabled"}
    assert payload["total"] == 1
    assert payload["enabled"] is True
    assert payload["groups"] == [
        {
            "key": "planning",
            "label": "Planning",
            "used_when": "Used when Jarvis plans or schedules",
            "items": [
                {
                    "id": payload["groups"][0]["items"][0]["id"],
                    "text": "The maid comes Tuesdays",
                    "category": "schedule",
                    "kind": "fact",
                    "provenance": payload["groups"][0]["items"][0]["provenance"],
                    "next": None,
                }
            ],
        }
    ]
    item = payload["groups"][0]["items"][0]
    assert re.fullmatch(r"You told me · \d{1,2} [A-Z][a-z]{2}", item["provenance"])


async def test_list_groups_by_category_and_omits_empty_groups(db, sample_user):
    await _memory(db, sample_user, "Arjun is my brother", category="person")
    await _memory(db, sample_user, "Home is in Indiranagar", category="home")
    await _memory(db, sample_user, "the maid comes Tuesdays", category="schedule")
    await _memory(db, sample_user, "no caffeine after 2pm", category="preference")
    await _memory(db, sample_user, "want to visit Ladakh", category="other")
    registry = build_default_registry()

    result = await _run(registry, db, sample_user, "memory.list", {})
    groups = result.output["groups"]

    # Grouped by domain: schedules are Planning, the rest (person, home, preference,
    # other) default to Looked up. Empty groups are omitted.
    assert [group["key"] for group in groups] == ["planning", "looked_up"]
    assert [group["label"] for group in groups] == ["Planning", "Looked up"]
    assert all(group["used_when"] for group in groups)
    assert [item["text"] for item in groups[0]["items"]] == ["the maid comes Tuesdays"]
    assert {item["text"] for item in groups[1]["items"]} == {
        "Arjun is my brother",
        "Home is in Indiranagar",
        "no caffeine after 2pm",
        "want to visit Ladakh",
    }
    assert result.output["total"] == 5


async def test_list_empty_has_no_groups_and_preformats_occurrences(db, sample_user):
    registry = build_default_registry()

    empty = await _run(registry, db, sample_user, "memory.list", {})
    assert empty.output == {"groups": [], "total": 0, "enabled": True}

    await _memory(
        db,
        sample_user,
        "the maid comes every day at 23:59",
        category="schedule",
        schedule={"weekdays": [0, 1, 2, 3, 4, 5, 6], "time": "23:59"},
    )
    result = await _run(registry, db, sample_user, "memory.list", {})
    next_label = result.output["groups"][0]["items"][0]["next"]
    assert re.fullmatch(r"[A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2}, 23:59", next_label)


async def test_list_preformats_provenance_for_both_sources(db, sample_user):
    await _memory(
        db,
        sample_user,
        "told fact",
        category="other",
        created_at=datetime(2026, 10, 12, 10, 0),
    )
    await _memory(
        db,
        sample_user,
        "learned fact",
        category="other",
        source="journal_extracted",
        created_at=datetime(2026, 10, 3, 4, 0),
    )
    registry = build_default_registry()

    result = await _run(registry, db, sample_user, "memory.list", {})
    items = result.output["groups"][0]["items"]

    assert sorted(item["provenance"] for item in items) == [
        "Learned from your journal · 3 Oct",
        "You told me · 12 Oct",
    ]


async def test_list_includes_forgotten_only_when_asked(db, sample_user):
    remembered = await _memory(db, sample_user, "the maid comes Tuesdays", category="schedule")
    await _memory(db, sample_user, "old fact")
    forgotten = await _run(
        build_default_registry(), db, sample_user, "memory.list", {"status": "active"}
    )
    assert forgotten.output["total"] == 2

    from app.domains.memory import service as memory_service

    await memory_service.forget_memory(db, remembered)
    active = await _run(build_default_registry(), db, sample_user, "memory.list", {})
    assert [item["text"] for group in active.output["groups"] for item in group["items"]] == [
        "old fact"
    ]
    every = await _run(build_default_registry(), db, sample_user, "memory.list", {"status": "all"})
    assert every.output["total"] == 2
    forgotten_next = [
        item
        for group in every.output["groups"]
        for item in group["items"]
        if item["text"] == "the maid comes Tuesdays"
    ][0]
    assert forgotten_next["next"] is None


# --- memory.remember --------------------------------------------------------


async def test_remember_saves_fact_with_next_and_offers_forget_undo(db, sample_user):
    registry = build_default_registry()

    result = await _run(
        registry,
        db,
        sample_user,
        "memory.remember",
        {
            "text": "The maid comes Tuesdays and Fridays around 10",
            "category": "schedule",
            "schedule": {"weekdays": [1, 4], "time": "10:00"},
        },
    )

    assert result.output["saved"] is True
    assert result.output["text"] == "The maid comes Tuesdays and Fridays around 10"
    assert re.fullmatch(r"[A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2}, 10:00", result.output["next"])
    memories = await list_memories(db, sample_user.id)
    assert [memory.text for memory in memories] == ["The maid comes Tuesdays and Fridays around 10"]
    assert memories[0].category == "schedule"
    assert memories[0].source_message_id is None
    assert result.undo is not None
    assert result.undo.capability == "memory.forget"
    assert result.undo.params == {"memory_id": result.output["memory_id"]}


async def test_remember_passes_message_provenance_through(db, sample_user):
    capability = build_default_registry().get("memory.remember")
    params = capability.input_schema.model_validate({"text": "Amma's birthday is 14 Nov"})

    await capability.run(
        CapabilityContext(
            db=db, user_id=sample_user.id, today=date.today(), message_id="message-7"
        ),
        params,
    )

    memory = (await list_memories(db, sample_user.id))[0]
    assert memory.source_message_id == "message-7"


async def test_remember_is_idempotent(db, sample_user):
    registry = build_default_registry()
    first = await _run(
        registry, db, sample_user, "memory.remember", {"text": "The maid comes Tuesdays"}
    )
    second = await _run(
        registry, db, sample_user, "memory.remember", {"text": "the  maid comes   TUESDAYS"}
    )

    assert first.output["memory_id"] == second.output["memory_id"]
    assert len(await list_memories(db, sample_user.id)) == 1


async def test_remember_refuses_without_writing_when_memory_is_paused(db, sample_user):
    settings = await settings_service.get_or_create(db, sample_user.id)
    settings.memory_enabled = False
    await db.flush()
    registry = build_default_registry()

    result = await _run(
        registry, db, sample_user, "memory.remember", {"text": "The maid comes Tuesdays"}
    )

    assert result.output["saved"] is False
    assert "paused" in result.output["reason"].lower()
    assert result.undo is None
    assert await list_memories(db, sample_user.id) == []


async def test_list_reports_enabled_false_but_still_shows_facts_when_paused(db, sample_user):
    await _memory(db, sample_user, "The maid comes Tuesdays", category="schedule")
    settings = await settings_service.get_or_create(db, sample_user.id)
    settings.memory_enabled = False
    await db.flush()
    registry = build_default_registry()

    result = await _run(registry, db, sample_user, "memory.list", {})

    assert result.output["enabled"] is False
    assert result.output["total"] == 1


# --- memory.update and its self-undo ---------------------------------------


async def test_update_changes_text_and_undo_restores_the_previous_value(db, sample_user):
    memory = await _memory(db, sample_user, "the maid comes Tuesdays", category="schedule")
    registry = build_default_registry()

    result = await _run(
        registry,
        db,
        sample_user,
        "memory.update",
        {"memory_id": memory.id, "text": "the maid comes Wednesdays"},
    )

    assert result.output["text"] == "the maid comes Wednesdays"
    assert result.undo is not None
    assert result.undo.capability == "memory.update"
    assert result.undo.params == {"memory_id": memory.id, "text": "the maid comes Tuesdays"}

    await _undo(db, sample_user, result)
    restored = (await list_memories(db, sample_user.id))[0]
    assert restored.text == "the maid comes Tuesdays"


async def test_update_can_clear_the_schedule_and_undo_restores_it(db, sample_user):
    schedule = {"weekdays": [1], "time": "10:00", "duration_minutes": 60}
    memory = await _memory(
        db, sample_user, "the maid comes Tuesdays", category="schedule", schedule=schedule
    )
    registry = build_default_registry()

    result = await _run(
        registry, db, sample_user, "memory.update", {"memory_id": memory.id, "schedule": None}
    )
    assert result.output["next"] is None
    assert result.undo.params["schedule"] == schedule

    await _undo(db, sample_user, result)
    restored = (await list_memories(db, sample_user.id))[0]
    assert restored.schedule == schedule


async def test_update_unknown_memory_is_a_model_visible_error(db, sample_user):
    registry = build_default_registry()

    with pytest.raises(ValueError, match="not found"):
        await _run(registry, db, sample_user, "memory.update", {"memory_id": "nope", "text": "x"})


# --- forget / restore and their undo chain ---------------------------------


async def test_forget_hides_and_undo_restores(db, sample_user):
    memory = await _memory(db, sample_user, "the maid comes Tuesdays", category="schedule")
    registry = build_default_registry()

    result = await _run(registry, db, sample_user, "memory.forget", {"memory_id": memory.id})

    assert result.output["status"] == "forgotten"
    assert result.undo is not None
    assert result.undo.capability == "memory.restore"
    assert await list_memories(db, sample_user.id) == []

    await _undo(db, sample_user, result)
    restored = await list_memories(db, sample_user.id)
    assert [item.text for item in restored] == ["the maid comes Tuesdays"]
    assert restored[0].status == "active"


async def test_restore_is_hidden_and_undoes_forget(db, sample_user):
    memory = await _memory(db, sample_user, "a fact")
    from app.domains.memory import service as memory_service

    await memory_service.forget_memory(db, memory)
    registry = build_default_registry()

    result = await _run(registry, db, sample_user, "memory.restore", {"memory_id": memory.id})

    assert result.output["status"] == "active"
    assert result.undo is not None
    assert result.undo.capability == "memory.forget"


# --- clear_all --------------------------------------------------------------


async def test_clear_all_forgets_every_fact(db, sample_user):
    await _memory(db, sample_user, "fact one")
    await _memory(db, sample_user, "fact two")
    await _memory(db, sample_user, "fact three")
    registry = build_default_registry()

    capability = registry.get("memory.clear_all")
    result = await capability.run(_ctx(db, sample_user), capability.input_schema())

    assert result.output == {"forgotten": 3}
    assert await list_memories(db, sample_user.id) == []
    every = await list_memories(db, sample_user.id, status="all")
    assert len(every) == 3
    assert result.undo is None


def test_clear_all_stages_a_readable_confirmation_summary():
    from app.ai.trust import summarize

    capability = build_default_registry().get("memory.clear_all")

    summary = summarize(capability, capability.input_schema())

    assert "forget everything" in summary.lower()


# --- Exposure constants the Assistant prompt relies on ---------------------


def test_memory_remember_and_list_are_core_tools():
    from app.ai.tool_discovery import CORE_TOOL_NAMES

    assert "memory.remember" in CORE_TOOL_NAMES
    assert "memory.list" in CORE_TOOL_NAMES
    registry = build_default_registry()
    for name in ("memory.remember", "memory.list"):
        # Core membership is declared on the Capability (ADR-0049).
        assert registry.get(name).core
        assert not registry.get(name).hidden


def test_memory_schedule_schema_accepts_the_documented_wire_shape():
    schedule = MemorySchedule.model_validate({"weekdays": [4, 1], "time": "10:00"})
    assert schedule.weekdays == [1, 4]
    assert schedule.time == "10:00"
    assert schedule.duration_minutes is None


def test_memory_next_occurrence_uses_the_turn_clock_not_the_server_clock():
    """A paused fact's derived next is computed in the user's timezone (ADR-0008)."""
    from app.domains.memory.service import next_occurrence

    now = datetime(2026, 10, 26, 8, 0, tzinfo=KOLKATA)  # Monday
    occurrence = next_occurrence({"weekdays": [1], "time": "10:00"}, now, KOLKATA)

    assert occurrence == datetime(2026, 10, 27, 10, 0, tzinfo=KOLKATA)
    assert occurrence.astimezone(UTC) == datetime(2026, 10, 27, 4, 30, tzinfo=UTC)
    assert occurrence - now == timedelta(hours=26)


# --- The Settings pause switch (REST + read-only helper) -------------------


async def test_settings_toggle_round_trips_through_the_rest_api(client, sample_user):
    headers = {"Authorization": f"Bearer {_token_for(sample_user.id)}"}

    patched = await client.patch("/api/settings", headers=headers, json={"memory_enabled": False})
    assert patched.status_code == 200, patched.text
    assert patched.json()["memory_enabled"] is False
    assert patched.headers.get("x-data-effects") == "settings"

    memories = await client.get("/api/memories", headers=headers)
    assert memories.json()["enabled"] is False

    re_enabled = await client.patch("/api/settings", headers=headers, json={"memory_enabled": True})
    assert re_enabled.json()["memory_enabled"] is True
    assert (await client.get("/api/settings", headers=headers)).json()["memory_enabled"] is True


def _token_for(user_id: str) -> str:
    from app.core.auth.service import create_token

    return create_token(user_id)


async def test_get_memory_enabled_helper_is_read_only(db, sample_user):
    from sqlalchemy import select

    from app.domains.settings.models import UserSettings

    assert await settings_service.get_memory_enabled(db, sample_user.id) is True
    assert (await db.execute(select(UserSettings))).scalars().all() == []


# --- Private facts stated in the Conversation (#543 T3) ---------------------

_PAN = "ABCDE1234F"  # a fixture PAN  # pragma: allowlist secret


def _owned(model, user_id):
    return select(model).where(model.user_id == user_id)


async def test_remember_private_stores_an_encrypted_fact_and_never_returns_the_value(
    db, sample_user
):
    from app.domains.memory import private

    registry = build_default_registry()

    result = await _run(
        registry, db, sample_user, "memory.remember", {"text": _PAN.lower(), "private": "pan"}
    )

    assert result.output["saved"] is True
    assert result.output["private"] is True
    assert result.output["text"] == "PAN"
    assert "privately" in result.output["reason"]
    assert _PAN not in str(result.output) and _PAN.lower() not in str(result.output)
    assert result.views == []
    assert (await private.private_values(db, sample_user.id)).pan == _PAN
    row = await db.get(Memory, result.output["memory_id"])
    assert row.category == "private" and row.text == "PAN"
    assert _PAN.encode() not in row.value_encrypted
    assert result.undo.capability == "memory.forget"


async def test_remember_private_params_dump_and_repr_carry_the_mask(db, sample_user):
    capability = build_default_registry().get("memory.remember")

    params = capability.input_schema.model_validate({"text": _PAN, "private": "pan"})

    assert params.model_dump(mode="json")["text"] == "••••"
    assert params.model_dump()["text"] == "••••"
    assert _PAN not in repr(params) and _PAN not in str(params)
    # A plain fact is untouched.
    plain = capability.input_schema.model_validate({"text": "Arjun is my brother"})
    assert plain.model_dump(mode="json")["text"] == "Arjun is my brother"


async def test_remember_private_audit_and_action_rows_hold_only_the_mask(db, sample_user):
    from app.ai.trust import execute
    from app.domains.assistant_actions.models import AssistantAction
    from app.domains.audit.models import AiAuditLog

    capability = build_default_registry().get("memory.remember")
    params = capability.input_schema.model_validate(
        {"text": "1990-04-07", "private": "date_of_birth"}
    )

    outcome = await execute(
        db, user_id=sample_user.id, conversation_id=None, capability=capability, params=params
    )

    assert outcome.result.output["saved"] is True
    audit = (await db.execute(_owned(AiAuditLog, sample_user.id))).scalars().all()
    actions = (await db.execute(_owned(AssistantAction, sample_user.id))).scalars().all()
    assert audit and actions
    for row in audit:
        assert "1990" not in row.input_summary and "1990" not in str(row.output_data)
    for row in actions:
        assert row.params["text"] == "••••"


async def test_remember_private_refuses_an_invalid_value_without_echoing_it(db, sample_user):
    registry = build_default_registry()

    result = await _run(
        registry, db, sample_user, "memory.remember", {"text": "NOTAPAN-99", "private": "pan"}
    )

    assert result.output["saved"] is False
    assert "PAN" in result.output["reason"]
    assert "NOTAPAN" not in str(result.output)
    assert await list_memories(db, sample_user.id) == []


async def test_remember_private_validation_errors_hide_the_input(db, sample_user):
    from pydantic import ValidationError

    capability = build_default_registry().get("memory.remember")

    with pytest.raises(ValidationError) as caught:
        capability.input_schema.model_validate({"text": "SENTINEL-X", "private": "passport"})

    assert "SENTINEL-X" not in str(caught.value)


async def test_remember_private_replacement_undo_restores_the_previous_value(db, sample_user):
    from app.domains.memory import private

    registry = build_default_registry()
    await _run(
        registry, db, sample_user, "memory.remember", {"text": "Asha", "private": "first_name"}
    )
    second = await _run(
        registry, db, sample_user, "memory.remember", {"text": "Asha R", "private": "first_name"}
    )
    assert second.undo.capability == "memory.restore"
    assert (await private.private_values(db, sample_user.id)).first_name == "Asha R"

    await _undo(db, sample_user, second)

    assert (await private.private_values(db, sample_user.id)).first_name == "Asha"


async def test_remember_private_respects_the_pause_toggle(db, sample_user):
    from app.domains.memory import private

    settings = await settings_service.get_or_create(db, sample_user.id)
    settings.memory_enabled = False
    await db.flush()

    result = await _run(
        build_default_registry(),
        db,
        sample_user,
        "memory.remember",
        {"text": _PAN, "private": "pan"},
    )

    assert result.output["saved"] is False
    assert await private.private_state(db, sample_user.id) == []


async def test_memory_list_never_shows_private_facts(db, sample_user):
    from app.domains.memory import private

    await private.set_private(db, sample_user.id, "pan", None, _PAN)
    await _memory(db, sample_user, "Arjun is my brother", category="person")

    result = await _run(build_default_registry(), db, sample_user, "memory.list", {})

    assert result.output["total"] == 1
    assert "PAN" not in str(result.output) and _PAN not in str(result.output)
    assert _PAN not in str(result.views[0].params)


def test_private_masks_for_call_reads_only_a_private_remember():
    from app.ai.capabilities.memory import private_masks_for_call

    assert private_masks_for_call("memory__remember", {"text": "Arjun is my brother"}) == []
    assert private_masks_for_call("tasks__create", {"text": _PAN, "private": "pan"}) == []
    patterns = private_masks_for_call("memory__remember", {"text": _PAN, "private": "pan"})
    assert patterns and all(not p.search("nothing here") for p in patterns)
    assert any(p.search(f"my pan is {_PAN.lower()}") for p in patterns)


# --- Scoped memory (#552 T2) --------------------------------------------------


async def test_search_finds_a_looked_up_memory_by_plain_words(db, sample_user):
    await _memory(db, sample_user, "Passport expires 14 March 2031", domain="looked_up")
    await _memory(db, sample_user, "No meetings before 10", domain="planning", kind="rule")
    registry = build_default_registry()

    result = await _run(registry, db, sample_user, "memory.search", {"query": "passport expiry"})

    assert [m["text"] for m in result.output["matches"]] == ["Passport expires 14 March 2031"]
    none = await _run(registry, db, sample_user, "memory.search", {"query": "visa"})
    assert none.output["matches"] == []


async def test_remember_names_the_group_and_keeps_the_domain_kind_and_quote(db, sample_user):
    registry = build_default_registry()

    result = await _run(
        registry,
        db,
        sample_user,
        "memory.remember",
        {"text": "No meetings before 10", "domain": "planning", "kind": "rule"},
    )

    assert result.output["saved"] is True
    assert result.output["saved_under"] == "Planning"
    assert (result.output["domain"], result.output["kind"]) == ("planning", "rule")


async def test_a_ninth_everywhere_remember_writes_nothing_and_lists_the_eight(db, sample_user):
    for index in range(8):
        await _memory(db, sample_user, f"Always {index}", domain="everywhere")
    registry = build_default_registry()

    result = await _run(
        registry,
        db,
        sample_user,
        "memory.remember",
        {"text": "A ninth", "domain": "everywhere"},
    )

    assert result.output["saved"] is False
    assert len(result.output["everywhere"]) == 8
    assert result.undo is None


async def test_update_can_move_a_memory_and_a_corrected_preference_is_not_a_fact(db, sample_user):
    fact = await _memory(db, sample_user, "Coffee at 8", category="other", domain="looked_up")
    registry = build_default_registry()

    moved = await _run(
        registry, db, sample_user, "memory.update", {"memory_id": fact.id, "domain": "food"}
    )
    assert moved.output["saved_under"] == "Food"
    assert moved.undo.params["domain"] == "looked_up"

    corrected = await _run(
        registry, db, sample_user, "memory.update", {"memory_id": fact.id, "category": "preference"}
    )
    assert corrected.output["kind"] == "preference"
    assert corrected.output["domain"] == "food"


async def test_a_refused_move_into_everywhere_changes_nothing_and_raises(db, sample_user):
    for index in range(8):
        await _memory(db, sample_user, f"Always {index}", domain="everywhere")
    rule = await _memory(db, sample_user, "No calls before 10", domain="planning", kind="rule")
    registry = build_default_registry()

    with pytest.raises(ValueError, match="Everywhere already holds 8"):
        await _run(
            registry,
            db,
            sample_user,
            "memory.update",
            {"memory_id": rule.id, "text": "No calls before 11", "domain": "everywhere"},
        )

    await db.refresh(rule)
    assert (rule.text, rule.domain) == ("No calls before 10", "planning")


async def test_a_former_preference_takes_its_new_categorys_kind(db, sample_user):
    pref = await _memory(
        db, sample_user, "Likes Ravi", category="preference", kind="preference", domain="looked_up"
    )
    registry = build_default_registry()

    result = await _run(
        registry, db, sample_user, "memory.update", {"memory_id": pref.id, "category": "person"}
    )

    assert result.output["kind"] == "fact"


def test_a_task_scheduled_for_a_date_alone_loads_planning():
    capability = build_default_registry().get("tasks.create")

    def domain_for(params: dict):
        return capability.memory_domain_for(capability.input_schema.model_validate(params))

    assert domain_for({"title": "Deep work", "scheduled_date": "2026-12-05"}) == "planning"
    assert domain_for({"title": "Deep work", "scheduled_time": "09:00"}) == "planning"
    assert domain_for({"title": "Buy milk"}) is None
