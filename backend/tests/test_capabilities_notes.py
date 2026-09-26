"""Capability tests for the notes domain."""

from datetime import date

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.notes import (
    AddNoteInput,
    CreateNoteListInput,
    DeleteNoteInput,
    LinkNoteListInput,
    ListNoteListsInput,
    SearchNotesInput,
    TagNoteInput,
    UnlinkNoteListInput,
)
from app.ai.capabilities.views import get_view_component_spec
from app.domains.notes import service as notes_service
from app.domains.tasks.models import Task

NOTE_CAPABILITIES = (
    "notes.search",
    "notes.lists",
    "notes.add",
    "notes.tag",
    "notes.create_list",
    "notes.link",
    "notes.unlink",
    "notes.delete",
    "notes.delete_list",
)


def _context(db, user):
    return CapabilityContext(db=db, user_id=user.id, today=date.today())


async def _apply_undo(db, user, result):
    registry = build_default_registry()
    undo = registry.get(result.undo.capability)
    params = undo.input_schema.model_validate(result.undo.params)
    return await undo.run(_context(db, user), params)


def test_every_notes_capability_is_registered_with_the_right_scope():
    registry = build_default_registry()

    for name in NOTE_CAPABILITIES:
        assert registry.get(name) is not None, name

    assert registry.get("notes.search").permission_scope is PermissionScope.read
    assert registry.get("notes.lists").permission_scope is PermissionScope.read
    assert registry.get("notes.add").permission_scope is PermissionScope.write
    assert registry.get("notes.tag").permission_scope is PermissionScope.write
    assert registry.get("notes.create_list").permission_scope is PermissionScope.write
    assert registry.get("notes.link").permission_scope is PermissionScope.write
    assert registry.get("notes.unlink").permission_scope is PermissionScope.write
    assert registry.get("notes.delete").permission_scope is PermissionScope.destructive
    assert registry.get("notes.delete_list").permission_scope is PermissionScope.destructive


def test_notes_list_view_component_is_registered_with_both_forms_and_no_actions():
    spec = get_view_component_spec("notes.list")

    assert spec is not None
    assert spec.form == "both"
    assert spec.actions == {}


async def test_search_returns_favourites_first_and_the_notes_view(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Date notes")
    await notes_service.create_note(
        db, sample_user.id, {"list_id": note_list.id, "title": "Walk in the park"}
    )
    await notes_service.create_note(
        db,
        sample_user.id,
        {"list_id": note_list.id, "title": "Pottery class", "is_favourite": True},
    )

    capability = build_default_registry().get("notes.search")
    result = await capability.run(_context(db, sample_user), SearchNotesInput(query="note"))

    assert result.output["matched"] is True
    assert [note["title"] for note in result.output["notes"]] == [
        "Pottery class",
        "Walk in the park",
    ]
    assert result.output["notes"][0]["is_favourite"] is True
    assert result.output["total"] == 2
    assert len(result.views) == 1
    assert result.views[0].component_id == "notes.list"
    assert result.views[0].params["notes"] == result.output["notes"]


async def test_search_with_no_match_reports_matched_false(db, sample_user):
    await notes_service.create_note_list(db, sample_user.id, "Date notes")

    capability = build_default_registry().get("notes.search")
    result = await capability.run(_context(db, sample_user), SearchNotesInput(query="gift"))

    assert result.output["matched"] is False
    assert result.output["total"] == 0
    assert result.output["notes"] == []
    assert result.views[0].component_id == "notes.list"


async def test_search_index_lists_every_list_with_counts(db, sample_user):
    date_list = await notes_service.create_note_list(db, sample_user.id, "Date notes")
    gifts = await notes_service.create_note_list(db, sample_user.id, "Gifts")
    await notes_service.create_note(
        db, sample_user.id, {"list_id": date_list.id, "title": "Pottery class"}
    )
    await notes_service.create_note(
        db, sample_user.id, {"list_id": gifts.id, "title": "Espresso machine"}
    )
    await notes_service.create_note(
        db, sample_user.id, {"list_id": gifts.id, "title": "Linen sheets"}
    )

    capability = build_default_registry().get("notes.search")
    result = await capability.run(_context(db, sample_user), SearchNotesInput())

    index = {entry["name"]: entry["count"] for entry in result.output["lists"]}
    assert index == {"Date notes": 1, "Gifts": 2}


async def test_search_returns_a_tag_index_and_each_notes_tags(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Recipes")
    await notes_service.create_note(
        db,
        sample_user.id,
        {"list_id": note_list.id, "title": "Dal", "tags": ["tried", "good"]},
    )
    await notes_service.create_note(
        db,
        sample_user.id,
        {"list_id": note_list.id, "title": "Paneer", "tags": ["Tried", "quick"]},
    )

    capability = build_default_registry().get("notes.search")
    result = await capability.run(_context(db, sample_user), SearchNotesInput())

    tag_index = {entry["tag"].casefold(): entry["count"] for entry in result.output["tags"]}
    assert tag_index == {"tried": 2, "good": 1, "quick": 1}
    assert [entry["tag"].casefold() for entry in result.output["tags"]] == [
        "tried",
        "good",
        "quick",
    ]
    tags_by_title = {note["title"]: note["tags"] for note in result.output["notes"]}
    assert tags_by_title["Dal"] == ["tried", "good"]
    assert tags_by_title["Paneer"] == ["Tried", "quick"]


async def test_search_tag_index_is_empty_when_no_note_is_tagged(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Recipes")
    await notes_service.create_note(db, sample_user.id, {"list_id": note_list.id, "title": "Dal"})

    capability = build_default_registry().get("notes.search")
    result = await capability.run(_context(db, sample_user), SearchNotesInput())

    assert result.output["tags"] == []


async def test_lists_capability_returns_counts_and_linked_tasks(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Date notes")
    await notes_service.create_note(
        db, sample_user.id, {"list_id": note_list.id, "title": "Pottery class"}
    )
    task = Task(user_id=sample_user.id, title="Wedding planning", status="confirmed")
    db.add(task)
    await db.flush()
    await notes_service.link_task(db, sample_user.id, note_list, task.id)

    capability = build_default_registry().get("notes.lists")
    result = await capability.run(_context(db, sample_user), ListNoteListsInput())

    assert len(result.output["lists"]) == 1
    summary = result.output["lists"][0]
    assert summary["name"] == "Date notes"
    assert summary["note_count"] == 1
    assert summary["linked_tasks"] == [{"id": task.id, "title": "Wedding planning"}]


async def test_add_creates_the_list_and_offers_an_undo_to_delete(db, sample_user):
    capability = build_default_registry().get("notes.add")
    result = await capability.run(
        _context(db, sample_user),
        AddNoteInput(list="Gifts", title="Espresso machine", favourite=True),
    )

    lists = await notes_service.list_note_lists(db, sample_user.id)
    assert [note_list.name for note_list in lists] == ["Gifts"]
    assert result.output["list_name"] == "Gifts"
    assert result.output["is_favourite"] is True
    assert result.undo is not None
    assert result.undo.capability == "notes.delete"
    assert result.undo.params == {"note_id": result.output["note_id"]}

    await _apply_undo(db, sample_user, result)
    assert await notes_service.list_notes(db, sample_user.id) == []


async def test_add_reuses_an_existing_list(db, sample_user):
    capability = build_default_registry().get("notes.add")
    await capability.run(_context(db, sample_user), AddNoteInput(list="Gifts", title="One"))
    await capability.run(_context(db, sample_user), AddNoteInput(list="gifts", title="Two"))

    lists = await notes_service.list_note_lists(db, sample_user.id)
    assert len(lists) == 1
    assert len(await notes_service.list_notes(db, sample_user.id)) == 2


async def test_add_persists_normalized_tags(db, sample_user):
    capability = build_default_registry().get("notes.add")
    result = await capability.run(
        _context(db, sample_user),
        AddNoteInput(
            list="Recipes",
            title="Dal",
            tags=[" tried ", "Good", "good", ""],
        ),
    )

    note = await notes_service.get_note(db, sample_user.id, result.output["note_id"])
    assert note.tags == ["tried", "Good"]


async def test_tag_adds_tags_without_duplicating_case_insensitively(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Recipes")
    note = await notes_service.create_note(
        db, sample_user.id, {"list_id": note_list.id, "title": "Dal", "tags": ["tried"]}
    )

    capability = build_default_registry().get("notes.tag")
    result = await capability.run(
        _context(db, sample_user), TagNoteInput(note_id=note.id, add_tags=["Good", "good"])
    )

    assert result.output["note_id"] == note.id
    assert result.output["tags"] == ["tried", "Good"]
    persisted = await notes_service.get_note(db, sample_user.id, note.id)
    assert persisted.tags == ["tried", "Good"]


async def test_tag_removes_tags_case_insensitively(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Recipes")
    note = await notes_service.create_note(
        db,
        sample_user.id,
        {"list_id": note_list.id, "title": "Dal", "tags": ["Tried", "Good"]},
    )

    capability = build_default_registry().get("notes.tag")
    result = await capability.run(
        _context(db, sample_user), TagNoteInput(note_id=note.id, remove_tags=["tried"])
    )

    assert result.output["tags"] == ["Good"]


async def test_tag_adds_and_removes_in_one_call(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Recipes")
    note = await notes_service.create_note(
        db,
        sample_user.id,
        {"list_id": note_list.id, "title": "Dal", "tags": ["Tried", "Good"]},
    )

    capability = build_default_registry().get("notes.tag")
    result = await capability.run(
        _context(db, sample_user),
        TagNoteInput(note_id=note.id, add_tags=["meh"], remove_tags=["GOOD"]),
    )

    assert result.output["tags"] == ["Tried", "meh"]


async def test_tag_offers_an_undo_that_restores_the_previous_tags(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Recipes")
    note = await notes_service.create_note(
        db, sample_user.id, {"list_id": note_list.id, "title": "Dal", "tags": ["tried"]}
    )

    capability = build_default_registry().get("notes.tag")
    result = await capability.run(
        _context(db, sample_user),
        TagNoteInput(note_id=note.id, add_tags=["meh"], remove_tags=["tried"]),
    )

    assert result.output["tags"] == ["meh"]
    assert result.undo is not None
    assert result.undo.capability == "notes.tag"

    await _apply_undo(db, sample_user, result)
    restored = await notes_service.get_note(db, sample_user.id, note.id)
    assert restored.tags == ["tried"]


async def test_tag_unknown_note_is_a_tool_error(db, sample_user):
    capability = build_default_registry().get("notes.tag")

    with pytest.raises(ValueError, match="not found"):
        await capability.run(
            _context(db, sample_user), TagNoteInput(note_id="missing", add_tags=["tried"])
        )


async def test_create_list_offers_an_undo_to_delete_list(db, sample_user):
    capability = build_default_registry().get("notes.create_list")
    result = await capability.run(
        _context(db, sample_user), CreateNoteListInput(name="Gifts", description="Presents")
    )

    assert result.output["name"] == "Gifts"
    assert result.undo is not None
    assert result.undo.capability == "notes.delete_list"
    assert result.undo.params == {"list_id": result.output["list_id"]}

    await _apply_undo(db, sample_user, result)
    assert await notes_service.list_note_lists(db, sample_user.id) == []


async def test_link_offers_an_undo_to_unlink(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Date notes")
    task = Task(user_id=sample_user.id, title="Wedding planning", status="confirmed")
    db.add(task)
    await db.flush()

    capability = build_default_registry().get("notes.link")
    result = await capability.run(
        _context(db, sample_user), LinkNoteListInput(list="Date notes", task_id=task.id)
    )

    assert result.output["list_name"] == "Date notes"
    assert result.undo is not None
    assert result.undo.capability == "notes.unlink"
    assert result.undo.params == {"list": note_list.id, "task_id": task.id}
    assert len(await notes_service.list_linked_tasks(db, sample_user.id, note_list.id)) == 1

    await _apply_undo(db, sample_user, result)
    assert await notes_service.list_linked_tasks(db, sample_user.id, note_list.id) == []


async def test_link_unknown_list_is_a_tool_error(db, sample_user):
    capability = build_default_registry().get("notes.link")

    with pytest.raises(ValueError, match="not found"):
        await capability.run(
            _context(db, sample_user), LinkNoteListInput(list="Nope", task_id="whatever")
        )


async def test_unlink_removes_the_link(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Date notes")
    task = Task(user_id=sample_user.id, title="Wedding planning", status="confirmed")
    db.add(task)
    await db.flush()
    await notes_service.link_task(db, sample_user.id, note_list, task.id)

    capability = build_default_registry().get("notes.unlink")
    await capability.run(
        _context(db, sample_user), UnlinkNoteListInput(list="Date notes", task_id=task.id)
    )

    assert await notes_service.list_linked_tasks(db, sample_user.id, note_list.id) == []


async def test_delete_removes_the_note(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Date notes")
    note = await notes_service.create_note(
        db, sample_user.id, {"list_id": note_list.id, "title": "Pottery class"}
    )

    capability = build_default_registry().get("notes.delete")
    result = await capability.run(_context(db, sample_user), DeleteNoteInput(note_id=note.id))

    assert result.output["note_id"] == note.id
    assert await notes_service.get_note(db, sample_user.id, note.id) is None


async def test_search_is_user_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_list = await notes_service.create_note_list(db, other.id, "Their notes")
    await notes_service.create_note(
        db, other.id, {"list_id": other_list.id, "title": "Their secret note"}
    )

    capability = build_default_registry().get("notes.search")
    result = await capability.run(_context(db, sample_user), SearchNotesInput())

    assert result.output["matched"] is False
    assert result.output["notes"] == []
