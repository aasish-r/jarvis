"""Domain service tests for the notes domain."""

import pytest

from app.domains.notes import service
from app.domains.tasks.models import Task


async def _make_list(db, user_id, name="Date notes"):
    return await service.create_note_list(db, user_id, name)


async def _make_note(db, user_id, list_id, title, **kwargs):
    return await service.create_note(db, user_id, {"list_id": list_id, "title": title, **kwargs})


async def test_create_and_resolve_note_list(db, sample_user):
    created = await service.create_note_list(db, sample_user.id, "  Date notes  ")

    assert created.name == "Date notes"
    assert created.description == ""
    assert await service.get_note_list(db, sample_user.id, created.id) is created
    by_name = await service.resolve_note_list(db, sample_user.id, "date NOTES")
    assert by_name is not None
    assert by_name.id == created.id
    assert await service.resolve_note_list(db, sample_user.id, created.id) is not None


async def test_duplicate_list_name_is_rejected_case_insensitively(db, sample_user):
    await service.create_note_list(db, sample_user.id, "Date notes")

    with pytest.raises(ValueError):
        await service.create_note_list(db, sample_user.id, "date NOTES")


async def test_get_or_create_note_list_reuses_the_existing_list(db, sample_user):
    first = await service.get_or_create_note_list(db, sample_user.id, "Gifts")
    second = await service.get_or_create_note_list(db, sample_user.id, "gifts")

    assert first.id == second.id
    assert len(await service.list_note_lists(db, sample_user.id)) == 1


async def test_update_and_delete_note_list(db, sample_user):
    created = await service.create_note_list(db, sample_user.id, "Date notes")
    updated = await service.update_note_list(
        db, created, {"name": "Dates", "description": "Things to do together"}
    )
    assert updated.name == "Dates"
    assert updated.description == "Things to do together"

    await service.delete_note_list(db, updated)
    assert await service.get_note_list(db, sample_user.id, created.id) is None


async def test_update_note_list_rejects_blank_and_duplicate_names(db, sample_user):
    first = await service.create_note_list(db, sample_user.id, "Date notes")
    await service.create_note_list(db, sample_user.id, "Gifts")

    with pytest.raises(ValueError):
        await service.update_note_list(db, first, {"name": "   "})
    with pytest.raises(ValueError):
        await service.update_note_list(db, first, {"name": "gifts"})


async def test_create_update_and_delete_note(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    note = await _make_note(
        db,
        sample_user.id,
        note_list.id,
        "Pottery class",
        body="On Lavelle Road",
        url="https://example.com/pottery",
    )
    assert note.title == "Pottery class"
    assert note.is_favourite is False

    updated = await service.update_note(
        db, note, {"title": "Pottery workshop", "is_favourite": True}
    )
    assert updated.title == "Pottery workshop"
    assert updated.is_favourite is True

    await service.delete_note(db, updated)
    assert await service.get_note(db, sample_user.id, note.id) is None


async def test_create_note_rejects_blank_title_and_unknown_list(db, sample_user):
    note_list = await _make_list(db, sample_user.id)

    with pytest.raises(ValueError):
        await _make_note(db, sample_user.id, note_list.id, "   ")
    with pytest.raises(ValueError):
        await _make_note(db, sample_user.id, "does-not-exist", "Orphan")


async def test_list_notes_ranks_favourites_first(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    await _make_note(db, sample_user.id, note_list.id, "Ordinary")
    await _make_note(db, sample_user.id, note_list.id, "Starred", is_favourite=True)

    notes = await service.list_notes(db, sample_user.id)

    assert [note.title for note in notes] == ["Starred", "Ordinary"]


async def test_list_notes_filters_favourites_only(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    await _make_note(db, sample_user.id, note_list.id, "Ordinary")
    await _make_note(db, sample_user.id, note_list.id, "Starred", is_favourite=True)

    favourites = await service.list_notes(db, sample_user.id, favourites_only=True)

    assert [note.title for note in favourites] == ["Starred"]


async def test_list_notes_query_matches_list_name_title_and_note(db, sample_user):
    note_list = await _make_list(db, sample_user.id, "Date notes")
    await _make_note(db, sample_user.id, note_list.id, "Pottery class", body="On Lavelle Road")
    other = await _make_list(db, sample_user.id, "Shopping notes")
    await _make_note(db, sample_user.id, other.id, "Linen sheets")

    assert [i.title for i in await service.list_notes(db, sample_user.id, query="date")] == [
        "Pottery class"
    ]
    assert [i.title for i in await service.list_notes(db, sample_user.id, query="pottery")] == [
        "Pottery class"
    ]
    assert [i.title for i in await service.list_notes(db, sample_user.id, query="lavelle")] == [
        "Pottery class"
    ]


async def test_list_notes_query_falls_back_to_any_token(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    await _make_note(db, sample_user.id, note_list.id, "Pottery class", body="On Lavelle Road")
    await _make_note(db, sample_user.id, note_list.id, "Linen sheets")

    tokens = await service.list_notes(db, sample_user.id, query="road pottery")

    assert [note.title for note in tokens] == ["Pottery class"]


async def test_list_notes_scopes_to_a_single_list(db, sample_user):
    first = await _make_list(db, sample_user.id, "Date notes")
    second = await _make_list(db, sample_user.id, "Gifts")
    await _make_note(db, sample_user.id, first.id, "Pottery class")
    await _make_note(db, sample_user.id, second.id, "Espresso machine")

    notes = await service.list_notes(db, sample_user.id, list_id=second.id)

    assert [note.title for note in notes] == ["Espresso machine"]


async def test_link_and_unlink_task_are_idempotent(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    task = await _make_task(db, sample_user.id, "Wedding planning")

    await service.link_task(db, sample_user.id, note_list, task.id)
    await service.link_task(db, sample_user.id, note_list, task.id)
    linked = await service.list_linked_tasks(db, sample_user.id, note_list.id)
    assert [t.id for t in linked] == [task.id]

    await service.unlink_task(db, sample_user.id, note_list, task.id)
    await service.unlink_task(db, sample_user.id, note_list, task.id)
    assert await service.list_linked_tasks(db, sample_user.id, note_list.id) == []


async def test_link_task_rejects_a_foreign_task(db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    note_list = await _make_list(db, sample_user.id)
    foreign = await _make_task(db, other.id, "Not mine")

    with pytest.raises(ValueError):
        await service.link_task(db, sample_user.id, note_list, foreign.id)


async def test_notes_are_user_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_list = await _make_list(db, other.id, "Their notes")
    other_note = await _make_note(db, other.id, other_list.id, "Their note")

    assert await service.list_note_lists(db, sample_user.id) == []
    assert await service.list_notes(db, sample_user.id) == []
    assert await service.get_note_list(db, sample_user.id, other_list.id) is None
    assert await service.get_note(db, sample_user.id, other_note.id) is None
    assert await service.list_linked_tasks(db, sample_user.id, other_list.id) == []


async def test_delete_note_list_removes_its_notes_and_links(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    await _make_note(db, sample_user.id, note_list.id, "Pottery class")
    task = await _make_task(db, sample_user.id, "Wedding planning")
    await service.link_task(db, sample_user.id, note_list, task.id)

    await service.delete_note_list(db, note_list)

    assert await service.list_notes(db, sample_user.id, list_id=note_list.id) == []
    assert await service.list_linked_tasks(db, sample_user.id, note_list.id) == []


async def test_tags_normalize_on_create_and_default_to_empty(db, sample_user):
    note_list = await _make_list(db, sample_user.id)

    plain = await _make_note(db, sample_user.id, note_list.id, "Plain")
    assert plain.tags == []

    tagged = await _make_note(
        db,
        sample_user.id,
        note_list.id,
        "Pottery class",
        tags=["  tried ", "", "  TRIED", "Good", "good"],
    )
    # Trimmed, blanks dropped, case-fold deduped, first-seen casing preserved.
    assert tagged.tags == ["tried", "Good"]


async def test_tags_normalize_on_update_and_empty_list_clears(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    note = await _make_note(db, sample_user.id, note_list.id, "Pottery", tags=["Tried"])

    updated = await service.update_note(db, note, {"tags": [" good ", "GOOD", "tried"]})
    assert updated.tags == ["good", "tried"]

    cleared = await service.update_note(db, updated, {"tags": []})
    assert cleared.tags == []


async def test_list_tags_groups_case_insensitively_and_counts(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    await _make_note(db, sample_user.id, note_list.id, "Ramen", tags=["Tried", "good"])
    await _make_note(db, sample_user.id, note_list.id, "Pho", tags=["tried"])
    await _make_note(db, sample_user.id, note_list.id, "Udon", tags=["tried"])

    tags = await service.list_tags(db, sample_user.id)

    # "Tried" and "tried" collapse; the more frequent spelling is the display Tag.
    assert tags == [
        {"tag": "tried", "count": 3},
        {"tag": "good", "count": 1},
    ]


async def test_list_tags_orders_by_count_then_display_tag(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    await _make_note(db, sample_user.id, note_list.id, "A", tags=["tried", "great"])
    await _make_note(db, sample_user.id, note_list.id, "B", tags=["tried", "good"])

    tags = await service.list_tags(db, sample_user.id)

    assert tags == [
        {"tag": "tried", "count": 2},
        {"tag": "good", "count": 1},
        {"tag": "great", "count": 1},
    ]


async def test_list_tags_breaks_spelling_ties_lexicographically(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    await _make_note(db, sample_user.id, note_list.id, "A", tags=["Apple"])
    await _make_note(db, sample_user.id, note_list.id, "B", tags=["apple"])

    tags = await service.list_tags(db, sample_user.id)

    assert tags == [{"tag": "Apple", "count": 2}]


async def test_list_tags_is_user_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_list = await _make_list(db, other.id, "Their notes")
    await _make_note(db, other.id, other_list.id, "Their note", tags=["secret"])

    assert await service.list_tags(db, sample_user.id) == []


async def test_tag_limits_are_enforced(db, sample_user):
    note_list = await _make_list(db, sample_user.id)

    with pytest.raises(ValueError):
        await _make_note(db, sample_user.id, note_list.id, "Too long", tags=["x" * 51])

    within_limit = await _make_note(
        db, sample_user.id, note_list.id, "Exactly twenty", tags=[f"tag-{i}" for i in range(20)]
    )
    assert len(within_limit.tags) == 20

    with pytest.raises(ValueError):
        await _make_note(
            db, sample_user.id, note_list.id, "Too many", tags=[f"tag-{i}" for i in range(21)]
        )


async def test_list_notes_filters_by_tags_with_and_semantics(db, sample_user):
    note_list = await _make_list(db, sample_user.id)
    await _make_note(db, sample_user.id, note_list.id, "Both", tags=["tried", "good"])
    await _make_note(db, sample_user.id, note_list.id, "Only tried", tags=["tried"])
    await _make_note(db, sample_user.id, note_list.id, "Only good", tags=["good"])
    await _make_note(db, sample_user.id, note_list.id, "None")

    tried = await service.list_notes(db, sample_user.id, tags=["tried"])
    assert {note.title for note in tried} == {"Both", "Only tried"}

    both = await service.list_notes(db, sample_user.id, tags=["tried", "good"])
    assert [note.title for note in both] == ["Both"]

    folded = await service.list_notes(db, sample_user.id, tags=["TRIED"])
    assert {note.title for note in folded} == {"Both", "Only tried"}


async def test_list_notes_query_matches_a_tag_value(db, sample_user):
    note_list = await _make_list(db, sample_user.id, "Recipes")
    await _make_note(db, sample_user.id, note_list.id, "Ramen", tags=["tried"])
    await _make_note(db, sample_user.id, note_list.id, "Sourdough", tags=["to-try"])

    matched = await service.list_notes(db, sample_user.id, query="tried")

    assert [note.title for note in matched] == ["Ramen"]


async def _make_task(db, user_id, title):
    task = Task(user_id=user_id, title=title, status="confirmed")
    db.add(task)
    await db.flush()
    return task
