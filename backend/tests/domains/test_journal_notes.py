"""Journal margin notes API and the read routes (#549, ADR-0059).

Notes are seeded the way the reader writes them (``JournalNote`` rows); the
reader itself is mocked at its interface wherever a route or job triggers it.
Everything else is real: the routes, the trust spine, the capability registry
and the Conversation's undo / approve routes.
"""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.ai.journal_reader import JournalReadResult
from app.core.models import InputSource, User
from app.core.time import today as user_today
from app.domains.journal import service as journal_service
from app.domains.journal.models import ExtractionReceipt, JournalNote
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task

READ = "app.ai.journal_reader.read_entry"
DAY = date(2026, 11, 20)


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


async def _user_id(db, email="notes@example.com") -> str:
    return await db.scalar(select(User.id).where(User.email == email))


async def _entry(client, auth_headers, db, text="Call Mum this weekend.", day=DAY) -> InputSource:
    await client.put(f"/api/journal/{day}", headers=auth_headers, json={"text": text})
    user_id = await _user_id(db)
    entry = await journal_service.get_entry(db, user_id, day)
    await db.refresh(entry)
    return entry


async def _note(db, entry, **fields) -> JournalNote:
    values = {
        "user_id": entry.user_id,
        "entry_date": entry.date,
        "input_source_id": entry.id,
        "source_line": "Call Mum this weekend.",
        "state": "needs_ok",
        "label": "Call Mum: when?",
        "choices": [
            {
                "id": "sat",
                "label": "Saturday",
                "capability": "tasks.create",
                "params": {"title": "Call Mum", "due_date": "2026-11-21"},
            },
            {"id": "skip", "label": "Leave it", "capability": None, "params": {}},
        ],
    }
    values.update(fields)
    note = JournalNote(**values)
    db.add(note)
    await db.commit()
    await db.refresh(note)
    await db.refresh(entry)
    return note


async def _tasks(db) -> list[Task]:
    return list((await db.scalars(select(Task))).all())


# --- list ---------------------------------------------------------------------


async def test_notes_list_oldest_first_with_choices(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    first = await _note(db, entry)
    second = await _note(
        db,
        entry,
        created_at=first.created_at + timedelta(seconds=5),
        source_line="Ran 5k.",
        state="done",
        label="Logged a 5k run",
        choices=[],
    )

    res = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)

    assert res.status_code == 200
    body = res.json()
    assert body["date"] == str(DAY)
    assert [n["id"] for n in body["notes"]] == [first.id, second.id]
    needs_ok, done = body["notes"]
    assert needs_ok["state"] == "needs_ok"
    assert [c["id"] for c in needs_ok["choices"]] == ["sat", "skip"]
    assert done["state"] == "done" and done["choices"] == []


async def test_notes_are_owner_scoped(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry)
    other = await client.post(
        "/api/auth/register",
        json={
            "email": "other-notes@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "O",
        },
    )
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}

    listed = await client.get(f"/api/journal/{DAY}/notes", headers=other_headers)
    chosen = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=other_headers, json={"choice_id": "sat"}
    )

    assert listed.json()["notes"] == []
    assert chosen.status_code == 404
    assert await _tasks(db) == []


async def test_a_notes_label_reads_the_live_record(client, auth_headers, db):
    """A change made through Discuss shows on the same note."""
    entry = await _entry(client, auth_headers, db)
    await _note(db, entry, state="needs_ok")
    chosen = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)
    note_id = chosen.json()["notes"][0]["id"]
    await client.post(
        f"/api/journal/notes/{note_id}/choose", headers=auth_headers, json={"choice_id": "sat"}
    )
    task = (await _tasks(db))[0]
    task_id = task.id
    task.title = "Call Mum on Sunday"
    await db.commit()

    res = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)

    note = res.json()["notes"][0]
    assert note["ref_type"] == "task" and note["ref_id"] == task_id
    assert note["label"] == "Task: Call Mum on Sunday"


# --- choose (AC6) -------------------------------------------------------------


async def test_a_needs_ok_note_applies_nothing_until_the_owner_taps(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    await _note(db, entry)

    res = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)

    assert res.json()["notes"][0]["state"] == "needs_ok"
    assert await _tasks(db) == []


async def test_choosing_runs_the_capability_and_the_note_becomes_done_with_undo(
    client, auth_headers, db
):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry)

    res = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "sat"}
    )

    assert res.status_code == 200
    body = res.json()
    assert body["state"] == "done"
    assert body["chosen_choice_id"] == "sat"
    assert body["choices"] == []
    assert body["assistant_action_id"]
    tasks = await _tasks(db)
    assert [t.title for t in tasks] == ["Call Mum"]
    assert body["ref_type"] == "task" and body["ref_id"] == tasks[0].id
    # Nothing was posted into the Conversation.
    conversation = await client.get("/api/conversation", headers=auth_headers)
    assert conversation.status_code == 200
    assert not [m for m in conversation.json().get("messages", []) if m["role"] == "assistant"]


async def test_choosing_leave_it_runs_nothing(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry)

    res = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "skip"}
    )

    assert res.json()["state"] == "declined"
    assert await _tasks(db) == []


async def test_a_choice_can_only_be_tapped_once_and_must_exist(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry)

    unknown = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "nope"}
    )
    first = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "sat"}
    )
    again = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "sat"}
    )

    assert unknown.status_code == 400
    assert first.status_code == 200
    assert again.status_code == 409
    assert len(await _tasks(db)) == 1


async def test_choosing_a_destructive_capability_stages_it_for_approval(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db, text="Dropped the gym task.")
    made = await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Gym", "priority": 3}
    )
    task_id = made.json()["id"]
    note = await _note(
        db,
        entry,
        source_line="Dropped the gym task.",
        label="Delete the gym task?",
        choices=[
            {
                "id": "delete",
                "label": "Delete it",
                "capability": "tasks.delete",
                "params": {"task_id": task_id},
            }
        ],
    )

    res = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "delete"}
    )

    body = res.json()
    assert body["state"] == "needs_ok"
    assert body["pending_action_id"] and body["choices"] == []
    task = await db.scalar(select(Task).where(Task.id == task_id))
    await db.refresh(task)
    assert task.deleted_at is None  # nothing applied until approved

    approve = await client.post(
        f"/api/conversation/pending-actions/{body['pending_action_id']}/approve",
        headers=auth_headers,
    )
    assert approve.status_code == 200
    listed = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)
    assert listed.json()["notes"][0]["state"] == "resolved"
    await db.refresh(task)
    assert task.deleted_at is not None


async def test_rejecting_the_staged_action_declines_the_note(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db, text="Dropped the gym task.")
    made = await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Gym", "priority": 3}
    )
    note = await _note(
        db,
        entry,
        source_line="Dropped the gym task.",
        label="Delete the gym task?",
        choices=[
            {
                "id": "delete",
                "label": "Delete it",
                "capability": "tasks.delete",
                "params": {"task_id": made.json()["id"]},
            }
        ],
    )
    staged = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "delete"}
    )

    await client.post(
        f"/api/conversation/pending-actions/{staged.json()['pending_action_id']}/reject",
        headers=auth_headers,
    )

    listed = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)
    assert listed.json()["notes"][0]["state"] == "declined"


# --- undo (AC8) -----------------------------------------------------------------


async def test_undo_through_the_actions_route_shows_the_note_as_undone(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db)
    note = await _note(db, entry)
    chosen = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "sat"}
    )
    action_id = chosen.json()["assistant_action_id"]
    assert [t.deleted_at is None for t in await _tasks(db)] == [True]

    undo = await client.post(f"/api/conversation/actions/{action_id}/undo", headers=auth_headers)
    assert undo.status_code == 200

    listed = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)
    body = listed.json()["notes"][0]
    assert body["state"] == "undone"
    assert body["assistant_action_id"] == action_id
    task = (await _tasks(db))[0]
    await db.refresh(task)
    assert task.deleted_at is not None


# --- "Read this entry" (AC15) and the reads' calm (AC16) ------------------------


async def test_extract_is_gone_for_todays_entry(client, auth_headers, db):
    today = await user_today(db, await _user_id(db))
    await client.put(f"/api/journal/{today}", headers=auth_headers, json={"text": "Ran 5k."})

    reader = AsyncMock(return_value=JournalReadResult())
    with patch(READ, reader):
        res = await client.post(f"/api/journal/{today}/extract", headers=auth_headers)

    assert res.status_code == 409
    reader.assert_not_awaited()


async def test_read_this_entry_reads_a_past_day_and_only_proposes(client, auth_headers, db):
    entry = await _entry(client, auth_headers, db, text="Paid rent.\nCall Mum this weekend.")
    reader = AsyncMock(return_value=JournalReadResult(made_call=True, notes_created=["n1", "n2"]))

    with patch(READ, reader):
        res = await client.post(f"/api/journal/{DAY}/extract", headers=auth_headers)

    assert res.status_code == 200
    assert res.json() == {"suggestion_count": 2}
    reader.assert_awaited_once()
    assert reader.await_args.args[3] == ["Paid rent.\nCall Mum this weekend."]
    assert reader.await_args.kwargs["past_day"] is True
    await db.refresh(entry)
    assert entry.extraction_status == "extracted"


async def test_read_this_entry_failure_marks_the_entry_failed(client, auth_headers, db):
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    entry = await _entry(client, auth_headers, db)
    entry_id = entry.id
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as raw:
        with patch(READ, AsyncMock(side_effect=RuntimeError("model outage"))):
            res = await raw.post(f"/api/journal/{DAY}/extract", headers=auth_headers)

    assert res.status_code == 500
    failed = await db.scalar(select(InputSource).where(InputSource.id == entry_id))
    await db.refresh(failed)
    assert failed.extraction_status == "failed"


async def test_read_this_entry_without_an_entry_is_404(client, auth_headers):
    res = await client.post("/api/journal/2026-01-01/extract", headers=auth_headers)
    assert res.status_code == 404


async def test_an_uncertain_read_leaves_a_note_and_adds_nothing_to_the_bell(
    client, auth_headers, db, monkeypatch
):
    """AC16: the margin note is the only trace; no Suggestion, no receipt."""
    today = await user_today(db, await _user_id(db))
    entry = await _entry(client, auth_headers, db, text="Call Mum this weekend.", day=today)

    async def uncertain_read(session, user_id, entry, targets, **kwargs):
        session.add(
            JournalNote(
                user_id=user_id,
                entry_date=entry.date,
                input_source_id=entry.id,
                source_line=targets[0],
                state="needs_ok",
                label="Call Mum: when?",
                choices=[{"id": "skip", "label": "Leave it", "capability": None, "params": {}}],
            )
        )
        await session.flush()
        return JournalReadResult(made_call=True, notes_created=["x"])

    from app.core import scheduler as scheduler_module

    monkeypatch.setattr("app.core.db.async_session", lambda: _SameSession(db), raising=True)
    with patch(READ, AsyncMock(side_effect=uncertain_read)):
        await scheduler_module._run_journal_extraction_job(entry.user_id, today)

    res = await client.get(f"/api/journal/{today}/notes", headers=auth_headers)
    assert [n["state"] for n in res.json()["notes"]] == ["needs_ok"]
    assert list((await db.scalars(select(Suggestion))).all()) == []
    assert list((await db.scalars(select(ExtractionReceipt))).all()) == []


class _SameSession:
    """An ``async_session()`` stand-in that hands the test's own session back."""

    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *exc):
        return False


# --- review fixes (#549 Wave 1 review) -------------------------------------------


class _ScriptedLLM:
    """The Assistant's model, scripted: one step per call, then a short line."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.calls: list[dict] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        from app.ai.llm import ChatChunk

        self.calls.append({"messages": list(messages), "tools": tools})
        index = len(self.calls) - 1
        chunks = self.steps[index] if index < len(self.steps) else [ChatChunk(text="Read.")]
        for chunk in chunks:
            yield chunk


def _tool_call(name: str, **arguments):
    from app.ai.llm import ChatChunk, ToolCall

    return [ChatChunk(tool_call=ToolCall(id=f"call-{name}", name=name, arguments=arguments))]


def _log_run(line: str):
    return _tool_call(
        "fitness__log_workout",
        log_type="run",
        journal_source_line=line,
        journal_label="Log a 5k run",
    )


async def _staged_delete_note(client, auth_headers, db, entry) -> tuple[JournalNote, str]:
    """A needs_ok note whose tapped choice staged a tasks.delete for approval."""
    made = await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Gym", "priority": 3}
    )
    note = await _note(
        db,
        entry,
        source_line="Dropped the gym task.",
        label="Delete the gym task?",
        choices=[
            {
                "id": "delete",
                "label": "Delete it",
                "capability": "tasks.delete",
                "params": {"task_id": made.json()["id"]},
            }
        ],
    )
    staged = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "delete"}
    )
    return note, staged.json()["pending_action_id"]


async def test_a_rejected_note_stays_declined_after_an_unrelated_write(client, auth_headers, db):
    """The outcome is read from the note's own pending action, not later activity."""
    entry = await _entry(client, auth_headers, db, text="Dropped the gym task.")
    note, pending_id = await _staged_delete_note(client, auth_headers, db, entry)
    await client.post(
        f"/api/conversation/pending-actions/{pending_id}/reject", headers=auth_headers
    )
    # An unrelated applied write afterwards (another note's tap records an action).
    other = await _note(
        db,
        entry,
        source_line="Ran 5k.",
        label="Log the run?",
        choices=[
            {
                "id": "log",
                "label": "Log it",
                "capability": "fitness.log_workout",
                "params": {"log_type": "run"},
            },
        ],
    )
    tapped = await client.post(
        f"/api/journal/notes/{other.id}/choose", headers=auth_headers, json={"choice_id": "log"}
    )
    assert tapped.json()["state"] == "done"

    listed = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)

    states = {n["id"]: n["state"] for n in listed.json()["notes"]}
    assert states[note.id] == "declined"


async def test_approving_a_destructive_choice_with_no_undo_resolves_the_note(
    client, auth_headers, db
):
    """``fitness.delete_log`` declares no undo, so approval records no action."""
    from app.domains.fitness.models import PhysicalFitnessLog

    entry = await _entry(client, auth_headers, db, text="That run never happened.")
    log = PhysicalFitnessLog(user_id=entry.user_id, date=DAY, log_type="run", status="confirmed")
    db.add(log)
    await db.commit()
    note = await _note(
        db,
        entry,
        source_line="That run never happened.",
        label="Delete the run?",
        choices=[
            {
                "id": "delete",
                "label": "Delete it",
                "capability": "fitness.delete_log",
                "params": {"log_id": log.id},
            }
        ],
    )
    staged = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "delete"}
    )

    approve = await client.post(
        f"/api/conversation/pending-actions/{staged.json()['pending_action_id']}/approve",
        headers=auth_headers,
    )

    assert approve.status_code == 200
    listed = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)
    assert listed.json()["notes"][0]["state"] == "resolved"


async def test_a_choice_the_capability_rejects_is_a_4xx_and_the_note_stays_open(
    client, auth_headers, db
):
    entry = await _entry(client, auth_headers, db, text="Worked out again.")
    note = await _note(
        db,
        entry,
        source_line="Worked out again.",
        label="Log it on the quota?",
        choices=[
            {
                "id": "log",
                "label": "Log it",
                "capability": "tasks.log_quota",
                "params": {"title": "a quota that does not exist"},
            }
        ],
    )

    res = await client.post(
        f"/api/journal/notes/{note.id}/choose", headers=auth_headers, json={"choice_id": "log"}
    )

    assert res.status_code == 422
    assert "quota" in res.json()["detail"]
    listed = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)
    assert listed.json()["notes"][0]["state"] == "needs_ok"


async def test_reading_a_past_entry_twice_does_not_duplicate_its_notes(
    client, auth_headers, db, monkeypatch
):
    """The second "Read this entry" skips lines that already carry a note."""
    await _entry(client, auth_headers, db, text="Ran 5k before lunch.\nCalled the plumber.")
    first = _ScriptedLLM(_log_run("Ran 5k before lunch."))
    second = _ScriptedLLM(_log_run("Ran 5k before lunch."))
    models = iter([first, second])
    monkeypatch.setattr("app.ai.assistant.get_assistant_llm", lambda: next(models))

    once = await client.post(f"/api/journal/{DAY}/extract", headers=auth_headers)
    twice = await client.post(f"/api/journal/{DAY}/extract", headers=auth_headers)

    assert once.json() == {"suggestion_count": 1}
    assert twice.json() == {"suggestion_count": 0}
    targets = second.calls[0]["messages"][0]["content"].split("TARGET LINES")[1].split("\n\n")[0]
    assert "Called the plumber." in targets
    assert "Ran 5k before lunch." not in targets
    listed = await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)
    assert [n["source_line"] for n in listed.json()["notes"]] == ["Ran 5k before lunch."]


async def test_a_past_day_do_it_logs_on_the_entrys_day_not_the_tap_day(
    client, auth_headers, db, monkeypatch
):
    from app.domains.fitness.models import PhysicalFitnessLog

    await _entry(client, auth_headers, db, text="Ran 5k before lunch.")
    monkeypatch.setattr(
        "app.ai.assistant.get_assistant_llm",
        lambda: _ScriptedLLM(_log_run("Ran 5k before lunch.")),
    )
    await client.post(f"/api/journal/{DAY}/extract", headers=auth_headers)
    [note] = (await client.get(f"/api/journal/{DAY}/notes", headers=auth_headers)).json()["notes"]

    tapped = await client.post(
        f"/api/journal/notes/{note['id']}/choose", headers=auth_headers, json={"choice_id": "do"}
    )

    assert tapped.json()["state"] == "done"
    [log] = (await db.scalars(select(PhysicalFitnessLog))).all()
    assert log.date == DAY
