"""Domain service tests for the ideas domain."""

import pytest

from app.domains.ideas import service
from app.domains.tasks.models import Task


async def _make_list(db, user_id, name="Date ideas"):
    return await service.create_idea_list(db, user_id, name)


async def _make_idea(db, user_id, list_id, title, **kwargs):
    return await service.create_idea(db, user_id, {"list_id": list_id, "title": title, **kwargs})


async def test_create_and_resolve_idea_list(db, sample_user):
    created = await service.create_idea_list(db, sample_user.id, "  Date ideas  ")

    assert created.name == "Date ideas"
    assert created.description == ""
    assert await service.get_idea_list(db, sample_user.id, created.id) is created
    by_name = await service.resolve_idea_list(db, sample_user.id, "date IDEAS")
    assert by_name is not None
    assert by_name.id == created.id
    assert await service.resolve_idea_list(db, sample_user.id, created.id) is not None


async def test_duplicate_list_name_is_rejected_case_insensitively(db, sample_user):
    await service.create_idea_list(db, sample_user.id, "Date ideas")

    with pytest.raises(ValueError):
        await service.create_idea_list(db, sample_user.id, "date IDEAS")


async def test_get_or_create_idea_list_reuses_the_existing_list(db, sample_user):
    first = await service.get_or_create_idea_list(db, sample_user.id, "Gifts")
    second = await service.get_or_create_idea_list(db, sample_user.id, "gifts")

    assert first.id == second.id
    assert len(await service.list_idea_lists(db, sample_user.id)) == 1


async def test_update_and_delete_idea_list(db, sample_user):
    created = await service.create_idea_list(db, sample_user.id, "Date ideas")
    updated = await service.update_idea_list(
        db, created, {"name": "Dates", "description": "Things to do together"}
    )
    assert updated.name == "Dates"
    assert updated.description == "Things to do together"

    await service.delete_idea_list(db, updated)
    assert await service.get_idea_list(db, sample_user.id, created.id) is None


async def test_update_idea_list_rejects_blank_and_duplicate_names(db, sample_user):
    first = await service.create_idea_list(db, sample_user.id, "Date ideas")
    await service.create_idea_list(db, sample_user.id, "Gifts")

    with pytest.raises(ValueError):
        await service.update_idea_list(db, first, {"name": "   "})
    with pytest.raises(ValueError):
        await service.update_idea_list(db, first, {"name": "gifts"})


async def test_create_update_and_delete_idea(db, sample_user):
    idea_list = await _make_list(db, sample_user.id)
    idea = await _make_idea(
        db,
        sample_user.id,
        idea_list.id,
        "Pottery class",
        note="On Lavelle Road",
        url="https://example.com/pottery",
    )
    assert idea.title == "Pottery class"
    assert idea.is_favourite is False

    updated = await service.update_idea(
        db, idea, {"title": "Pottery workshop", "is_favourite": True}
    )
    assert updated.title == "Pottery workshop"
    assert updated.is_favourite is True

    await service.delete_idea(db, updated)
    assert await service.get_idea(db, sample_user.id, idea.id) is None


async def test_create_idea_rejects_blank_title_and_unknown_list(db, sample_user):
    idea_list = await _make_list(db, sample_user.id)

    with pytest.raises(ValueError):
        await _make_idea(db, sample_user.id, idea_list.id, "   ")
    with pytest.raises(ValueError):
        await _make_idea(db, sample_user.id, "does-not-exist", "Orphan")


async def test_list_ideas_ranks_favourites_first(db, sample_user):
    idea_list = await _make_list(db, sample_user.id)
    await _make_idea(db, sample_user.id, idea_list.id, "Ordinary")
    await _make_idea(db, sample_user.id, idea_list.id, "Starred", is_favourite=True)

    ideas = await service.list_ideas(db, sample_user.id)

    assert [idea.title for idea in ideas] == ["Starred", "Ordinary"]


async def test_list_ideas_filters_favourites_only(db, sample_user):
    idea_list = await _make_list(db, sample_user.id)
    await _make_idea(db, sample_user.id, idea_list.id, "Ordinary")
    await _make_idea(db, sample_user.id, idea_list.id, "Starred", is_favourite=True)

    favourites = await service.list_ideas(db, sample_user.id, favourites_only=True)

    assert [idea.title for idea in favourites] == ["Starred"]


async def test_list_ideas_query_matches_list_name_title_and_note(db, sample_user):
    idea_list = await _make_list(db, sample_user.id, "Date ideas")
    await _make_idea(db, sample_user.id, idea_list.id, "Pottery class", note="On Lavelle Road")
    other = await _make_list(db, sample_user.id, "Shopping ideas")
    await _make_idea(db, sample_user.id, other.id, "Linen sheets")

    assert [i.title for i in await service.list_ideas(db, sample_user.id, query="date")] == [
        "Pottery class"
    ]
    assert [i.title for i in await service.list_ideas(db, sample_user.id, query="pottery")] == [
        "Pottery class"
    ]
    assert [i.title for i in await service.list_ideas(db, sample_user.id, query="lavelle")] == [
        "Pottery class"
    ]


async def test_list_ideas_query_falls_back_to_any_token(db, sample_user):
    idea_list = await _make_list(db, sample_user.id)
    await _make_idea(db, sample_user.id, idea_list.id, "Pottery class", note="On Lavelle Road")
    await _make_idea(db, sample_user.id, idea_list.id, "Linen sheets")

    tokens = await service.list_ideas(db, sample_user.id, query="road pottery")

    assert [idea.title for idea in tokens] == ["Pottery class"]


async def test_list_ideas_scopes_to_a_single_list(db, sample_user):
    first = await _make_list(db, sample_user.id, "Date ideas")
    second = await _make_list(db, sample_user.id, "Gifts")
    await _make_idea(db, sample_user.id, first.id, "Pottery class")
    await _make_idea(db, sample_user.id, second.id, "Espresso machine")

    ideas = await service.list_ideas(db, sample_user.id, list_id=second.id)

    assert [idea.title for idea in ideas] == ["Espresso machine"]


async def test_link_and_unlink_task_are_idempotent(db, sample_user):
    idea_list = await _make_list(db, sample_user.id)
    task = await _make_task(db, sample_user.id, "Wedding planning")

    await service.link_task(db, sample_user.id, idea_list, task.id)
    await service.link_task(db, sample_user.id, idea_list, task.id)
    linked = await service.list_linked_tasks(db, sample_user.id, idea_list.id)
    assert [t.id for t in linked] == [task.id]

    await service.unlink_task(db, sample_user.id, idea_list, task.id)
    await service.unlink_task(db, sample_user.id, idea_list, task.id)
    assert await service.list_linked_tasks(db, sample_user.id, idea_list.id) == []


async def test_link_task_rejects_a_foreign_task(db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    idea_list = await _make_list(db, sample_user.id)
    foreign = await _make_task(db, other.id, "Not mine")

    with pytest.raises(ValueError):
        await service.link_task(db, sample_user.id, idea_list, foreign.id)


async def test_ideas_are_user_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_list = await _make_list(db, other.id, "Their ideas")
    other_idea = await _make_idea(db, other.id, other_list.id, "Their idea")

    assert await service.list_idea_lists(db, sample_user.id) == []
    assert await service.list_ideas(db, sample_user.id) == []
    assert await service.get_idea_list(db, sample_user.id, other_list.id) is None
    assert await service.get_idea(db, sample_user.id, other_idea.id) is None
    assert await service.list_linked_tasks(db, sample_user.id, other_list.id) == []


async def test_delete_idea_list_removes_its_ideas_and_links(db, sample_user):
    idea_list = await _make_list(db, sample_user.id)
    await _make_idea(db, sample_user.id, idea_list.id, "Pottery class")
    task = await _make_task(db, sample_user.id, "Wedding planning")
    await service.link_task(db, sample_user.id, idea_list, task.id)

    await service.delete_idea_list(db, idea_list)

    assert await service.list_ideas(db, sample_user.id, list_id=idea_list.id) == []
    assert await service.list_linked_tasks(db, sample_user.id, idea_list.id) == []


async def _make_task(db, user_id, title):
    task = Task(user_id=user_id, title=title, status="confirmed")
    db.add(task)
    await db.flush()
    return task
