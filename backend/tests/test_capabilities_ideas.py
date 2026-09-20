"""Capability tests for the ideas domain."""

from datetime import date

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.ideas import (
    AddIdeaInput,
    CreateIdeaListInput,
    DeleteIdeaInput,
    LinkIdeaListInput,
    ListIdeaListsInput,
    SearchIdeasInput,
    UnlinkIdeaListInput,
)
from app.ai.capabilities.views import get_view_component_spec
from app.domains.ideas import service as ideas_service
from app.domains.tasks.models import Task

IDEA_CAPABILITIES = (
    "ideas.search",
    "ideas.lists",
    "ideas.add",
    "ideas.create_list",
    "ideas.link",
    "ideas.unlink",
    "ideas.delete",
    "ideas.delete_list",
)


def _context(db, user):
    return CapabilityContext(db=db, user_id=user.id, today=date.today())


async def _apply_undo(db, user, result):
    registry = build_default_registry()
    undo = registry.get(result.undo.capability)
    params = undo.input_schema.model_validate(result.undo.params)
    return await undo.run(_context(db, user), params)


def test_every_ideas_capability_is_registered_with_the_right_scope():
    registry = build_default_registry()

    for name in IDEA_CAPABILITIES:
        assert registry.get(name) is not None, name

    assert registry.get("ideas.search").permission_scope is PermissionScope.read
    assert registry.get("ideas.lists").permission_scope is PermissionScope.read
    assert registry.get("ideas.add").permission_scope is PermissionScope.write
    assert registry.get("ideas.create_list").permission_scope is PermissionScope.write
    assert registry.get("ideas.link").permission_scope is PermissionScope.write
    assert registry.get("ideas.unlink").permission_scope is PermissionScope.write
    assert registry.get("ideas.delete").permission_scope is PermissionScope.destructive
    assert registry.get("ideas.delete_list").permission_scope is PermissionScope.destructive


def test_ideas_list_view_component_is_registered_with_both_forms_and_no_actions():
    spec = get_view_component_spec("ideas.list")

    assert spec is not None
    assert spec.form == "both"
    assert spec.actions == {}


async def test_search_returns_favourites_first_and_the_ideas_view(db, sample_user):
    idea_list = await ideas_service.create_idea_list(db, sample_user.id, "Date ideas")
    await ideas_service.create_idea(
        db, sample_user.id, {"list_id": idea_list.id, "title": "Walk in the park"}
    )
    await ideas_service.create_idea(
        db,
        sample_user.id,
        {"list_id": idea_list.id, "title": "Pottery class", "is_favourite": True},
    )

    capability = build_default_registry().get("ideas.search")
    result = await capability.run(_context(db, sample_user), SearchIdeasInput(query="idea"))

    assert result.output["matched"] is True
    assert [idea["title"] for idea in result.output["ideas"]] == [
        "Pottery class",
        "Walk in the park",
    ]
    assert result.output["ideas"][0]["is_favourite"] is True
    assert result.output["total"] == 2
    assert len(result.views) == 1
    assert result.views[0].component_id == "ideas.list"
    assert result.views[0].params["ideas"] == result.output["ideas"]


async def test_search_with_no_match_reports_matched_false(db, sample_user):
    await ideas_service.create_idea_list(db, sample_user.id, "Date ideas")

    capability = build_default_registry().get("ideas.search")
    result = await capability.run(_context(db, sample_user), SearchIdeasInput(query="gift"))

    assert result.output["matched"] is False
    assert result.output["total"] == 0
    assert result.output["ideas"] == []
    assert result.views[0].component_id == "ideas.list"


async def test_search_index_lists_every_list_with_counts(db, sample_user):
    date_list = await ideas_service.create_idea_list(db, sample_user.id, "Date ideas")
    gifts = await ideas_service.create_idea_list(db, sample_user.id, "Gifts")
    await ideas_service.create_idea(
        db, sample_user.id, {"list_id": date_list.id, "title": "Pottery class"}
    )
    await ideas_service.create_idea(
        db, sample_user.id, {"list_id": gifts.id, "title": "Espresso machine"}
    )
    await ideas_service.create_idea(
        db, sample_user.id, {"list_id": gifts.id, "title": "Linen sheets"}
    )

    capability = build_default_registry().get("ideas.search")
    result = await capability.run(_context(db, sample_user), SearchIdeasInput())

    index = {entry["name"]: entry["count"] for entry in result.output["lists"]}
    assert index == {"Date ideas": 1, "Gifts": 2}


async def test_lists_capability_returns_counts_and_linked_tasks(db, sample_user):
    idea_list = await ideas_service.create_idea_list(db, sample_user.id, "Date ideas")
    await ideas_service.create_idea(
        db, sample_user.id, {"list_id": idea_list.id, "title": "Pottery class"}
    )
    task = Task(user_id=sample_user.id, title="Wedding planning", status="confirmed")
    db.add(task)
    await db.flush()
    await ideas_service.link_task(db, sample_user.id, idea_list, task.id)

    capability = build_default_registry().get("ideas.lists")
    result = await capability.run(_context(db, sample_user), ListIdeaListsInput())

    assert len(result.output["lists"]) == 1
    summary = result.output["lists"][0]
    assert summary["name"] == "Date ideas"
    assert summary["idea_count"] == 1
    assert summary["linked_tasks"] == [{"id": task.id, "title": "Wedding planning"}]


async def test_add_creates_the_list_and_offers_an_undo_to_delete(db, sample_user):
    capability = build_default_registry().get("ideas.add")
    result = await capability.run(
        _context(db, sample_user),
        AddIdeaInput(list="Gifts", title="Espresso machine", favourite=True),
    )

    lists = await ideas_service.list_idea_lists(db, sample_user.id)
    assert [idea_list.name for idea_list in lists] == ["Gifts"]
    assert result.output["list_name"] == "Gifts"
    assert result.output["is_favourite"] is True
    assert result.undo is not None
    assert result.undo.capability == "ideas.delete"
    assert result.undo.params == {"idea_id": result.output["idea_id"]}

    await _apply_undo(db, sample_user, result)
    assert await ideas_service.list_ideas(db, sample_user.id) == []


async def test_add_reuses_an_existing_list(db, sample_user):
    capability = build_default_registry().get("ideas.add")
    await capability.run(_context(db, sample_user), AddIdeaInput(list="Gifts", title="One"))
    await capability.run(_context(db, sample_user), AddIdeaInput(list="gifts", title="Two"))

    lists = await ideas_service.list_idea_lists(db, sample_user.id)
    assert len(lists) == 1
    assert len(await ideas_service.list_ideas(db, sample_user.id)) == 2


async def test_create_list_offers_an_undo_to_delete_list(db, sample_user):
    capability = build_default_registry().get("ideas.create_list")
    result = await capability.run(
        _context(db, sample_user), CreateIdeaListInput(name="Gifts", description="Presents")
    )

    assert result.output["name"] == "Gifts"
    assert result.undo is not None
    assert result.undo.capability == "ideas.delete_list"
    assert result.undo.params == {"list_id": result.output["list_id"]}

    await _apply_undo(db, sample_user, result)
    assert await ideas_service.list_idea_lists(db, sample_user.id) == []


async def test_link_offers_an_undo_to_unlink(db, sample_user):
    idea_list = await ideas_service.create_idea_list(db, sample_user.id, "Date ideas")
    task = Task(user_id=sample_user.id, title="Wedding planning", status="confirmed")
    db.add(task)
    await db.flush()

    capability = build_default_registry().get("ideas.link")
    result = await capability.run(
        _context(db, sample_user), LinkIdeaListInput(list="Date ideas", task_id=task.id)
    )

    assert result.output["list_name"] == "Date ideas"
    assert result.undo is not None
    assert result.undo.capability == "ideas.unlink"
    assert result.undo.params == {"list": idea_list.id, "task_id": task.id}
    assert len(await ideas_service.list_linked_tasks(db, sample_user.id, idea_list.id)) == 1

    await _apply_undo(db, sample_user, result)
    assert await ideas_service.list_linked_tasks(db, sample_user.id, idea_list.id) == []


async def test_link_unknown_list_is_a_tool_error(db, sample_user):
    capability = build_default_registry().get("ideas.link")

    with pytest.raises(ValueError, match="not found"):
        await capability.run(
            _context(db, sample_user), LinkIdeaListInput(list="Nope", task_id="whatever")
        )


async def test_unlink_removes_the_link(db, sample_user):
    idea_list = await ideas_service.create_idea_list(db, sample_user.id, "Date ideas")
    task = Task(user_id=sample_user.id, title="Wedding planning", status="confirmed")
    db.add(task)
    await db.flush()
    await ideas_service.link_task(db, sample_user.id, idea_list, task.id)

    capability = build_default_registry().get("ideas.unlink")
    await capability.run(
        _context(db, sample_user), UnlinkIdeaListInput(list="Date ideas", task_id=task.id)
    )

    assert await ideas_service.list_linked_tasks(db, sample_user.id, idea_list.id) == []


async def test_delete_removes_the_idea(db, sample_user):
    idea_list = await ideas_service.create_idea_list(db, sample_user.id, "Date ideas")
    idea = await ideas_service.create_idea(
        db, sample_user.id, {"list_id": idea_list.id, "title": "Pottery class"}
    )

    capability = build_default_registry().get("ideas.delete")
    result = await capability.run(_context(db, sample_user), DeleteIdeaInput(idea_id=idea.id))

    assert result.output["idea_id"] == idea.id
    assert await ideas_service.get_idea(db, sample_user.id, idea.id) is None


async def test_search_is_user_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    other_list = await ideas_service.create_idea_list(db, other.id, "Their ideas")
    await ideas_service.create_idea(
        db, other.id, {"list_id": other_list.id, "title": "Their secret idea"}
    )

    capability = build_default_registry().get("ideas.search")
    result = await capability.run(_context(db, sample_user), SearchIdeasInput())

    assert result.output["matched"] is False
    assert result.output["ideas"] == []
