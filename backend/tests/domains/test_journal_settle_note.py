"""``journal.settle_note``: the rail's way to accept, dismiss or edit-then-accept a note.

Run through the real trust spine and the Conversation's undo route, the way a
rail turn would; only the note rows are seeded.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.ai import trust
from app.ai.capabilities import build_default_registry
from app.domains.conversation.service import get_or_create_active
from app.domains.journal.models import JournalNote
from app.domains.tasks.models import Task
from tests.domains.test_journal_notes import DAY, _entry, _note, _user_id

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "notes@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "N",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def _settle(db, note_id, **params):
    registry = build_default_registry()
    capability = registry.get("journal.settle_note")
    user_id = await _user_id(db)
    conversation = await get_or_create_active(db, user_id)
    outcome = await trust.execute(
        db,
        user_id=user_id,
        conversation_id=conversation.id,
        capability=capability,
        params=capability.input_schema.model_validate({"note_id": note_id, **params}),
    )
    outcome.action_id = outcome.action.id if outcome.action is not None else None
    await db.commit()
    return outcome


async def _tasks(db):
    return list((await db.scalars(select(Task).where(Task.deleted_at.is_(None)))).all())


async def _reload(db, note_id):
    db.expire_all()
    return await db.scalar(select(JournalNote).where(JournalNote.id == note_id))


async def test_accept_runs_the_choice_and_one_undo_restores_the_note(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry, choices=_note_choices_one())
    note_id = note.id

    outcome = await _settle(db, note_id, action="accept")

    assert outcome.result.output["settled"] is True
    assert [t.title for t in await _tasks(db)] == ["Call Mum"]
    settled = await _reload(db, note_id)
    assert settled.state == "done" and settled.ref_type == "task"
    assert outcome.action is not None

    undo = await client.post(
        f"/api/conversation/actions/{outcome.action_id}/undo", headers=auth_headers
    )
    assert undo.status_code == 200
    assert await _tasks(db) == []
    restored = await _reload(db, note_id)
    assert restored.state == "needs_ok"
    assert [c["id"] for c in restored.choices] == ["sat"]
    assert restored.chosen_choice_id is None


async def test_accept_with_changes_applies_the_edited_params(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry, choices=_note_choices_one())

    await _settle(db, note.id, action="accept", changes={"due_date": "2026-11-23"})

    (task,) = await _tasks(db)
    assert str(task.due_date) == "2026-11-23"


async def test_dismiss_leaves_the_note_alone_and_undo_reopens_it(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry)
    note_id = note.id

    outcome = await _settle(db, note_id, action="dismiss")

    assert (await _reload(db, note_id)).state == "declined"
    assert await _tasks(db) == []
    await client.post(f"/api/conversation/actions/{outcome.action_id}/undo", headers=auth_headers)
    reopened = await _reload(db, note_id)
    assert reopened.state == "needs_ok" and len(reopened.choices) == 2


async def test_several_choices_ask_which_and_change_nothing(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry)

    outcome = await _settle(db, note.id, action="accept")

    assert outcome.result.output["settled"] is False
    assert "sat" in outcome.result.output["message"]
    assert outcome.action is None
    assert await _tasks(db) == []
    assert (await _reload(db, note.id)).state == "needs_ok"


async def test_a_settled_note_says_so_and_changes_nothing(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry, state="done", choices=[])

    outcome = await _settle(db, note.id, action="accept")

    assert outcome.result.output["settled"] is False
    assert "already done" in outcome.result.output["message"]
    assert outcome.action is None
    assert (await _reload(db, note.id)).state == "done"


async def test_a_missing_note_says_so(client, auth_headers, db):
    await _entry(client, auth_headers, db)

    outcome = await _settle(db, "no-such-note", action="dismiss")

    assert outcome.result.output["settled"] is False
    assert "no journal note" in outcome.result.output["message"]
    assert outcome.action is None


async def test_another_owners_note_reads_as_missing(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry, choices=_note_choices_one())
    other = await client.post(
        "/api/auth/register",
        json={
            "email": "other@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "O",
        },
    )
    assert other.status_code == 200
    registry = build_default_registry()
    capability = registry.get("journal.settle_note")
    other_id = await _user_id(db, "other@example.com")
    outcome = await trust.execute(
        db,
        user_id=other_id,
        conversation_id=None,
        capability=capability,
        params=capability.input_schema.model_validate({"note_id": note.id, "action": "accept"}),
    )
    assert outcome.result.output["settled"] is False
    assert await _tasks(db) == []


def _note_choices_one():
    return [
        {
            "id": "sat",
            "label": "Saturday",
            "capability": "tasks.create",
            "params": {"title": "Call Mum", "due_date": "2026-11-21"},
        }
    ]


async def test_settle_note_is_a_visible_write_and_restore_is_hidden():
    registry = build_default_registry()
    assert registry.get("journal.settle_note").hidden is False
    assert registry.get("journal.restore_note").hidden is True
    assert DAY  # the shared fixture day


@pytest.mark.parametrize(
    ("capability", "output", "expected"),
    [
        ("tasks.create", {"task_id": "t1"}, ("task", "t1")),
        ("memory.remember", {"memory_id": "m1"}, ("memory", "m1")),
        ("memory.link", {"link_id": "l1", "goal_id": "g1"}, ("link", "l1")),
        ("fitness.log_workout", {"log_id": "w1"}, ("fitness", "w1")),
        ("tasks.create", {"series_id": "s1"}, (None, None)),
    ],
)
async def test_one_helper_derives_the_undo_ref_for_every_output(capability, output, expected):
    """A done note's ref comes from one helper, whoever wrote the note."""
    from app.domains.journal.notes import ref_from_output

    assert ref_from_output(capability, output) == expected


async def test_target_lines_are_unique_stripped_and_skip_asked_lines():
    from app.ai.journal_reader import _target_lines
    from app.domains.journal.asked_lines import ASKED_PREFIX

    lines = _target_lines(
        [f"  Call Mum \n{ASKED_PREFIX}why?\nBuy milk", "Call Mum\n\nBuy milk\nRun"]
    )

    assert lines == ["Call Mum", "Buy milk", "Run"]
