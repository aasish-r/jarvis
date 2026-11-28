"""The journal reader at its boundary (#549 T2, ADR-0059).

Every test drives ``journal_reader.read_entry`` with a scripted fake model
against the real test database, the real Capability registry and the real trust
spine, then asserts what the owner would see: records, AssistantActions,
PendingActions, journal notes, journal prompts, and an untouched Conversation.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.ai import journal_reader
from app.ai.capabilities import build_default_registry
from app.ai.journal_reader import read_entry
from app.ai.llm import ChatChunk, ToolCall
from app.core.auth.service import create_token
from app.core.models import InputSource
from app.core.time import today
from app.domains.assistant_actions.models import AssistantAction, PendingAction
from app.domains.coaching.digest_models import CoachingDigestItem
from app.domains.conversation.models import Conversation
from app.domains.conversation.service import (
    append_message,
    get_active,
    get_or_create_active,
    list_messages,
)
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.journal.diff import compute_extraction_targets
from app.domains.journal.models import JournalNote
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task


class ScriptedLLM:
    """Plays one scripted model step per call, then answers with a short line."""

    def __init__(self, *steps: list[ChatChunk]):
        self.steps = list(steps)
        self.calls: list[dict] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls.append(
            {"messages": list(messages), "system_prompt": system_prompt, "tools": tools}
        )
        index = len(self.calls) - 1
        chunks = self.steps[index] if index < len(self.steps) else [ChatChunk(text="Read.")]
        for chunk in chunks:
            yield chunk


def _call(name: str, call_id: str = "c1", **arguments) -> list[ChatChunk]:
    return [ChatChunk(tool_call=ToolCall(id=call_id, name=name, arguments=arguments))]


class Journal:
    """One day's entry, read the way the journal service will read it."""

    def __init__(self, db, user_id: str, day):
        self.db = db
        self.user_id = user_id
        self.day = day
        self.entry: InputSource | None = None
        self.read_text: str | None = None

    async def write(self, text: str) -> InputSource:
        if self.entry is None:
            self.entry = InputSource(
                user_id=self.user_id, type="journal", content=text, date=self.day
            )
            self.db.add(self.entry)
        else:
            self.entry.content = text
        await self.db.flush()
        return self.entry

    async def read(self, llm, *, past_day: bool = False):
        targets = compute_extraction_targets(self.read_text, self.entry.content)
        result = await read_entry(
            self.db,
            self.user_id,
            self.entry,
            targets,
            past_day=past_day,
            llm=llm,
            registry=build_default_registry(),
        )
        self.read_text = self.entry.content
        return result


@pytest.fixture
async def journal(db, sample_user):
    return Journal(db, sample_user.id, await today(db, sample_user.id))


async def _notes(db, user_id) -> list[JournalNote]:
    return list(
        (
            await db.execute(
                select(JournalNote)
                .where(JournalNote.user_id == user_id)
                .order_by(JournalNote.created_at, JournalNote.id)
            )
        )
        .scalars()
        .all()
    )


async def _count(db, model, user_id) -> int:
    return (
        await db.execute(select(func.count()).select_from(model).where(model.user_id == user_id))
    ).scalar_one()


async def _tasks(db, user_id) -> list[Task]:
    return list(
        (await db.execute(select(Task).where(Task.user_id == user_id, Task.deleted_at.is_(None))))
        .scalars()
        .all()
    )


# --- AC4: done or decided applies at once -------------------------------------


@pytest.mark.asyncio
async def test_a_stated_workout_is_logged_with_a_done_note_beside_its_line(
    client, db, sample_user, journal
):
    await journal.write("Slept badly.\nRan 5k before lunch.")
    llm = ScriptedLLM(
        _call(
            "fitness__log_workout",
            log_type="run",
            value=5,
            unit="km",
            journal_source_line="Ran 5k before lunch.",
            journal_label="Logged a 5k run",
        )
    )

    result = await journal.read(llm)

    logs = (
        (
            await db.execute(
                select(PhysicalFitnessLog).where(PhysicalFitnessLog.user_id == sample_user.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(logs) == 1
    action = await db.get(AssistantAction, result.applied_action_ids[0])
    assert action.capability_name == "fitness.log_workout"
    assert action.conversation_id == result.conversation_id

    [note] = await _notes(db, sample_user.id)
    assert note.state == "done"
    assert note.source_line == "Ran 5k before lunch."
    assert note.label == "Logged a 5k run"
    assert note.assistant_action_id == action.id
    assert (note.ref_type, note.ref_id) == ("fitness", logs[0].id)
    assert result.notes_created == [note.id]

    # The write tools the model saw carry the journal's source-line argument.
    offered = {t["function"]["name"]: t["function"] for t in llm.calls[0]["tools"]}
    assert "journal_source_line" in offered["tasks__create"]["parameters"]["required"]
    assert "journal_source_line" not in offered["tasks__list"]["parameters"].get("properties", {})
    assert "journal__ask_owner" in offered

    # Undo is the Conversation's own route; nothing journal-specific.
    response = await client.post(
        f"/api/conversation/actions/{action.id}/undo",
        headers={"Authorization": f"Bearer {create_token(sample_user.id)}"},
    )
    assert response.status_code == 200
    assert await _count(db, PhysicalFitnessLog, sample_user.id) == 0


@pytest.mark.asyncio
async def test_a_decision_completes_the_task_it_names(db, sample_user, journal):
    task = Task(user_id=sample_user.id, title="Renew passport", status="confirmed")
    db.add(task)
    await db.flush()
    await journal.write("Let the passport go, the trip is off.")
    llm = ScriptedLLM(
        _call(
            "tasks__complete",
            task_id=task.id,
            journal_source_line="Let the passport go",
        )
    )

    result = await journal.read(llm)

    await db.refresh(task)
    assert task.status == "done"
    [note] = await _notes(db, sample_user.id)
    # A fragment of the line snaps to the whole line, so the margin can anchor.
    assert note.source_line == "Let the passport go, the trip is off."
    assert note.state == "done"
    assert (note.ref_type, note.ref_id) == ("task", task.id)
    assert result.applied_action_ids == [note.assistant_action_id]


@pytest.mark.asyncio
async def test_a_write_that_names_no_target_line_applies_nothing(db, sample_user, journal):
    await journal.write("Ran 5k before lunch.")
    llm = ScriptedLLM(
        _call("fitness__log_workout", log_type="run"),
        _call(
            "fitness__log_workout",
            "c2",
            log_type="run",
            journal_source_line="Something I never wrote",
        ),
    )

    result = await journal.read(llm)

    assert await _count(db, PhysicalFitnessLog, sample_user.id) == 0
    assert await _notes(db, sample_user.id) == []
    assert not result.changed
    tool_replies = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert "journal_source_line" in tool_replies[-1]["content"]


# --- AC5: wishes and venting change nothing ------------------------------------


@pytest.mark.asyncio
async def test_a_wish_or_a_vent_changes_nothing(db, sample_user, journal):
    await journal.write("I wish I could skip Monday.\nI should quit the gym, ugh.")
    llm = ScriptedLLM([ChatChunk(text="Nothing stated as done or decided.")])

    result = await journal.read(llm)

    assert result.made_call
    assert not result.changed
    assert await _notes(db, sample_user.id) == []
    assert await _count(db, AssistantAction, sample_user.id) == 0
    assert await _tasks(db, sample_user.id) == []
    # The journal rule rides in the system prompt of the same Assistant.
    system_prompt = llm.calls[0]["system_prompt"]
    assert "wish" in system_prompt and "SILENT JOURNAL READ" in system_prompt


@pytest.mark.asyncio
async def test_the_prompt_separates_an_intention_from_a_wish(db, sample_user, journal):
    await journal.write("Should call Mum this weekend.")
    llm = ScriptedLLM([ChatChunk(text="Asked.")])

    await journal.read(llm)

    system_prompt = llm.calls[0]["system_prompt"]
    assert "INTENTION" in system_prompt
    assert "journal__ask_owner" in system_prompt
    assert "never apply it silently" in system_prompt
    assert "I should quit the gym, ugh" in system_prompt
    assert "Should call Mum this weekend" in system_prompt


# --- AC6 + AC7: unclear asks, later writing settles ----------------------------


@pytest.mark.asyncio
async def test_an_unclear_item_waits_with_choices_and_later_writing_settles_it(
    db, sample_user, journal
):
    saturday = journal.day + timedelta(days=(5 - journal.day.weekday()) % 7)
    sunday = saturday + timedelta(days=1)
    await journal.write("Need to call Mum this weekend.")
    ask = ScriptedLLM(
        _call(
            "journal__ask_owner",
            source_line="Need to call Mum this weekend.",
            label="Call Mum: when?",
            choices=[
                {
                    "id": "sat",
                    "label": "Saturday",
                    "tool": "tasks__create",
                    "arguments": {"title": "Call Mum", "due_date": saturday.isoformat()},
                },
                {
                    "id": "sun",
                    "label": "Sunday",
                    "tool": "tasks__create",
                    "arguments": {"title": "Call Mum", "due_date": sunday.isoformat()},
                },
            ],
        )
    )

    first = await journal.read(ask)

    [note] = await _notes(db, sample_user.id)
    assert note.state == "needs_ok"
    assert note.source_line == "Need to call Mum this weekend."
    assert [c["id"] for c in note.choices] == ["sat", "sun", "leave"]
    assert note.choices[0]["capability"] == "tasks.create"
    assert note.choices[2]["capability"] is None
    assert first.notes_created == [note.id] and first.applied_action_ids == []
    assert await _tasks(db, sample_user.id) == []

    await journal.write("Need to call Mum this weekend.\nSunday, after lunch.")
    settle = ScriptedLLM(_call("journal__settle_note", note_id=note.id, choice_id="sun"))

    second = await journal.read(settle)

    # The open note was in the read's context, so the model could settle it.
    assert note.id in settle.calls[0]["messages"][0]["content"]
    [task] = await _tasks(db, sample_user.id)
    assert task.title == "Call Mum" and task.due_date == sunday
    await db.refresh(note)
    assert note.state == "done"
    assert note.chosen_choice_id == "sun"
    assert (note.ref_type, note.ref_id) == ("task", task.id)
    assert second.notes_settled == [note.id]
    assert second.applied_action_ids == [note.assistant_action_id]


@pytest.mark.asyncio
async def test_a_destructive_change_is_staged_by_the_trust_spine(db, sample_user, journal):
    task = Task(user_id=sample_user.id, title="Gym membership admin", status="confirmed")
    db.add(task)
    await db.flush()
    await journal.write("Done with the gym admin task, delete it.")
    llm = ScriptedLLM(
        _call(
            "tasks__delete",
            task_id=task.id,
            journal_source_line="Done with the gym admin task, delete it.",
        )
    )

    result = await journal.read(llm)

    assert await db.get(Task, task.id) is not None
    [pending] = (await db.execute(select(PendingAction))).scalars().all()
    assert pending.capability_name == "tasks.delete"
    [note] = await _notes(db, sample_user.id)
    assert note.state == "needs_ok"
    assert note.pending_action_id == pending.id
    assert note.choices == []
    assert result.staged_pending_action_ids == [pending.id]
    assert result.applied_action_ids == []


# --- AC10: reflective prompts, retired once answered ---------------------------


@pytest.mark.asyncio
async def test_a_reflective_thread_becomes_a_prompt_and_is_retired_once_answered(
    db, sample_user, journal
):
    await journal.write("Felt oddly flat after the promotion news.")
    llm = ScriptedLLM(
        _call("journal__add_prompt", question="What made the promotion news feel flat?")
    )

    first = await journal.read(llm)

    [prompt] = (await db.execute(select(CoachingDigestItem))).scalars().all()
    assert prompt.source == "journal"
    assert prompt.status == "pending"
    assert prompt.kind == "journal_question"
    assert prompt.day == journal.day
    assert first.prompts_added == [prompt.id]
    # A prompt is not a margin note.
    assert await _notes(db, sample_user.id) == []

    await journal.write(
        "Felt oddly flat after the promotion news.\n"
        "I think it is because I wanted the other team, not the title."
    )
    retire = ScriptedLLM(_call("journal__retire_prompt", prompt_id=prompt.id))

    second = await journal.read(retire)

    assert prompt.id in retire.calls[0]["messages"][0]["content"]
    await db.refresh(prompt)
    assert prompt.status == "retired"
    assert second.prompts_retired == [prompt.id]


# --- AC11 (T10): editing the line that settled a note corrects the same task ----


@pytest.mark.asyncio
async def test_editing_the_line_that_settled_a_note_corrects_the_same_task(
    db, sample_user, journal
):
    saturday = journal.day + timedelta(days=(5 - journal.day.weekday()) % 7 or 7)
    sunday = saturday + timedelta(days=1)
    await journal.write("Should call Mum this weekend.")
    ask = ScriptedLLM(
        _call(
            "journal__ask_owner",
            source_line="Should call Mum this weekend.",
            label="Call Mum: when?",
            choices=[
                {
                    "id": "sun",
                    "label": "Sunday",
                    "tool": "tasks__create",
                    "arguments": {"title": "Call Mum", "due_date": sunday.isoformat()},
                },
            ],
        )
    )
    await journal.read(ask)
    [note] = await _notes(db, sample_user.id)
    assert note.settled_line is None

    sunday_line = "Calling Mum on Sunday after lunch."
    await journal.write(f"Should call Mum this weekend.\n{sunday_line}")
    settle = ScriptedLLM(
        _call("journal__settle_note", note_id=note.id, choice_id="sun", source_line=sunday_line)
    )
    await journal.read(settle)

    await db.refresh(note)
    assert note.state == "done"
    assert note.settled_line == sunday_line
    assert note.source_line == "Should call Mum this weekend."
    [task] = await _tasks(db, sample_user.id)
    assert task.due_date == sunday

    saturday_line = "Calling Mum on Saturday after lunch."
    await journal.write(f"Should call Mum this weekend.\n{saturday_line}")
    correct = ScriptedLLM(
        _call(
            "tasks__update",
            task_id=task.id,
            due_date=saturday.isoformat(),
            journal_source_line=saturday_line,
            journal_label="Call Mum on Saturday",
            journal_corrects_note_id=note.id,
        )
    )

    result = await journal.read(correct)

    prompt = correct.calls[0]["messages"][0]["content"]
    assert "DONE NOTES" in prompt
    assert f"settled by line {sunday_line!r}" in prompt
    assert result.notes_corrected == [note.id] and result.notes_created == []
    assert len(await _notes(db, sample_user.id)) == 1
    [only_task] = await _tasks(db, sample_user.id)
    assert only_task.id == task.id and only_task.due_date == saturday
    await db.refresh(note)
    assert note.source_line == saturday_line and note.settled_line is None


@pytest.mark.asyncio
async def test_a_settle_without_a_named_line_records_the_target_line(db, sample_user, journal):
    await journal.write("Need to book the dentist.")
    ask = ScriptedLLM(
        _call(
            "journal__ask_owner",
            source_line="Need to book the dentist.",
            label="Dentist?",
            choices=[{"id": "skip", "label": "Skip"}],
        )
    )
    await journal.read(ask)
    [note] = await _notes(db, sample_user.id)
    await journal.write("Need to book the dentist.\nNot now.")
    await journal.read(
        ScriptedLLM(_call("journal__settle_note", note_id=note.id, choice_id="leave"))
    )
    await db.refresh(note)
    assert note.state == "declined" and note.settled_line == "Not now."


# --- AC11: an edited line corrects its action; deleting undoes nothing ---------


@pytest.mark.asyncio
async def test_an_edited_line_corrects_its_action_and_deleting_it_undoes_nothing(
    db, sample_user, journal
):
    friday = journal.day + timedelta(days=(4 - journal.day.weekday()) % 7 or 7)
    saturday = friday + timedelta(days=1)
    await journal.write("Booked the dentist for Friday.")
    create = ScriptedLLM(
        _call(
            "tasks__create",
            title="Dentist",
            due_date=friday.isoformat(),
            journal_source_line="Booked the dentist for Friday.",
            journal_label="Dentist on Friday",
        )
    )
    await journal.read(create)
    [note] = await _notes(db, sample_user.id)
    [task] = await _tasks(db, sample_user.id)
    first_action = note.assistant_action_id

    await journal.write("Booked the dentist for Saturday.")
    correct = ScriptedLLM(
        _call(
            "tasks__update",
            task_id=task.id,
            due_date=saturday.isoformat(),
            journal_source_line="Booked the dentist for Saturday.",
            journal_label="Dentist on Saturday",
            journal_corrects_note_id=note.id,
        )
    )

    second = await journal.read(correct)

    assert "DONE NOTES" in correct.calls[0]["messages"][0]["content"]
    await db.refresh(task)
    assert task.due_date == saturday
    await db.refresh(note)
    assert note.state == "done"
    assert note.source_line == "Booked the dentist for Saturday."
    assert note.label == "Dentist on Saturday"
    # The note keeps its first action, so Undo removes what the note created.
    assert note.assistant_action_id == first_action
    assert second.notes_corrected == [note.id]
    assert second.notes_created == []
    assert len(await _notes(db, sample_user.id)) == 1

    await journal.write("")
    silent = ScriptedLLM()
    third = await journal.read(silent)

    assert not third.made_call and silent.calls == []
    await db.refresh(note)
    assert note.state == "done"
    assert [t.id for t in await _tasks(db, sample_user.id)] == [task.id]


# --- AC12: nothing touches the Conversation -----------------------------------


@pytest.mark.asyncio
async def test_a_read_runs_in_a_hidden_thread_and_never_touches_the_conversation(
    db, sample_user, journal
):
    active = await get_or_create_active(db, sample_user.id)
    await append_message(db, active.id, "user", "What's on today?")
    await journal.write("Ran 5k before lunch.")
    llm = ScriptedLLM(
        _call(
            "fitness__log_workout",
            log_type="run",
            journal_source_line="Ran 5k before lunch.",
        ),
        [ChatChunk(text="Logged the run.")],
    )

    result = await journal.read(llm)

    assert (await get_active(db, sample_user.id)).id == active.id
    assert [m.content for m in await list_messages(db, active.id)] == ["What's on today?"]
    # The model saw only the read, never the Conversation's history.
    assert all("What's on today?" not in str(m) for m in llm.calls[0]["messages"])
    thread = await db.get(Conversation, result.conversation_id)
    assert thread.status == "journal" and thread.journal_day == journal.day
    roles = [m.role for m in await list_messages(db, thread.id)]
    assert roles == ["user", "assistant"]
    assert (await db.get(AssistantAction, result.applied_action_ids[0])).message_id is not None

    # The next read the same day reuses the day's one thread.
    await journal.write("Ran 5k before lunch.\nStretched after.")
    again = await journal.read(ScriptedLLM([ChatChunk(text="Nothing to do.")]))
    assert again.conversation_id == thread.id
    assert await _count(db, Conversation, sample_user.id) == 2
    assert len(await list_messages(db, thread.id)) == 4


@pytest.mark.asyncio
async def test_no_new_owner_lines_makes_no_call(db, sample_user, journal):
    await journal.write('Jarvis asked: "Renew passport" has waited 55 days. Still want it?')
    llm = ScriptedLLM()

    result = await journal.read(llm)

    assert result == journal_reader.JournalReadResult(made_call=False)
    assert llm.calls == []
    assert await _count(db, Conversation, sample_user.id) == 0


@pytest.mark.asyncio
async def test_asked_lines_are_context_never_targets(db, sample_user, journal):
    await journal.write(
        'Jarvis asked: "Renew passport" has waited 55 days. Still want it?\n'
        "Let it go, the trip is off."
    )
    llm = ScriptedLLM([ChatChunk(text="ok")])

    await journal.read(llm)

    read = llm.calls[0]["messages"][0]["content"]
    targets = read.split("TARGET LINES")[1].split("\n\n")[0]
    assert "- Let it go, the trip is off." in targets
    assert "Jarvis asked" not in targets


# --- AC15: a past day applies nothing ------------------------------------------


@pytest.mark.asyncio
async def test_a_past_day_turns_every_change_into_a_needs_ok_note(db, sample_user):
    yesterday = await today(db, sample_user.id) - timedelta(days=1)
    past = Journal(db, sample_user.id, yesterday)
    await past.write("Ran 5k before lunch.")
    llm = ScriptedLLM(
        _call(
            "fitness__log_workout",
            log_type="run",
            journal_source_line="Ran 5k before lunch.",
            journal_label="Log a 5k run",
        )
    )

    result = await past.read(llm, past_day=True)

    assert await _count(db, PhysicalFitnessLog, sample_user.id) == 0
    assert await _count(db, AssistantAction, sample_user.id) == 0
    [note] = await _notes(db, sample_user.id)
    assert note.state == "needs_ok"
    assert note.entry_date == yesterday
    assert note.choices[0] == {
        "id": "do",
        "label": "Do it",
        "capability": "fitness.log_workout",
        # The entry's day rides on the stored choice, never "today" at tap time.
        "params": {"log_type": "run", "date": yesterday.isoformat()},
    }
    assert result.applied_action_ids == []
    assert "past day" in llm.calls[0]["system_prompt"]

    # Later writing on a past day cannot settle it either.
    await past.write("Ran 5k before lunch.\nYes, log it.")
    settle = ScriptedLLM(_call("journal__settle_note", note_id=note.id, choice_id="do"))
    second = await past.read(settle, past_day=True)
    assert second.notes_settled == []
    await db.refresh(note)
    assert note.state == "needs_ok"
    assert await _count(db, PhysicalFitnessLog, sample_user.id) == 0


# --- AC16: uncertainty stays in the margin, never in the bell -------------------


@pytest.mark.asyncio
async def test_an_uncertain_read_adds_a_note_and_no_bell_suggestion(db, sample_user, journal):
    await journal.write("Maybe book the physio, or not, we'll see.\nCall Mum this weekend.")
    llm = ScriptedLLM(
        _call(
            "journal__ask_owner",
            source_line="Call Mum this weekend.",
            label="Call Mum: when?",
            choices=[
                {
                    "id": "sat",
                    "label": "Saturday",
                    "tool": "tasks__create",
                    "arguments": {"title": "Call Mum"},
                }
            ],
        ),
        _call(
            "journal__append",
            "c2",
            text="Jarvis was here",
            journal_source_line="Call Mum this weekend.",
        ),
    )

    await journal.read(llm)

    assert len(await _notes(db, sample_user.id)) == 1
    assert await _count(db, Suggestion, sample_user.id) == 0
    # A read never writes into the entry it is reading.
    assert "Jarvis was here" not in journal.entry.content
    refusal = [m for m in llm.calls[2]["messages"] if m["role"] == "tool"][-1]
    assert "not available while reading the journal" in refusal["content"]


# --- review fixes (#549 Wave 1 review) -------------------------------------------


@pytest.mark.asyncio
async def test_later_writing_that_declines_a_note_counts_as_a_change(db, sample_user, journal):
    """A "leave it" settle is a change the page shows, so the journal Effect fires."""
    await journal.write("Need to call Mum this weekend.")
    await journal.read(
        ScriptedLLM(
            _call(
                "journal__ask_owner",
                source_line="Need to call Mum this weekend.",
                label="Call Mum: when?",
                choices=[{"id": "sat", "label": "Saturday", "tool": None}],
            )
        )
    )
    [note] = await _notes(db, sample_user.id)

    await journal.write("Need to call Mum this weekend.\nActually, no need, she's visiting.")
    result = await journal.read(
        ScriptedLLM(_call("journal__settle_note", note_id=note.id, choice_id="sat"))
    )

    await db.refresh(note)
    assert note.state == "declined"
    assert result.notes_settled == [note.id]
    assert result.changed


@pytest.mark.asyncio
async def test_undo_on_a_corrected_note_removes_what_the_note_created(
    client, db, sample_user, journal
):
    friday = journal.day + timedelta(days=(4 - journal.day.weekday()) % 7 or 7)
    await journal.write("Booked the dentist for Friday.")
    await journal.read(
        ScriptedLLM(
            _call(
                "tasks__create",
                title="Dentist",
                due_date=friday.isoformat(),
                journal_source_line="Booked the dentist for Friday.",
            )
        )
    )
    [note] = await _notes(db, sample_user.id)
    [task] = await _tasks(db, sample_user.id)
    await journal.write("Booked the dentist for Saturday.")
    await journal.read(
        ScriptedLLM(
            _call(
                "tasks__update",
                task_id=task.id,
                due_date=(friday + timedelta(days=1)).isoformat(),
                journal_source_line="Booked the dentist for Saturday.",
                journal_corrects_note_id=note.id,
            )
        )
    )
    await db.commit()
    await db.refresh(note)

    response = await client.post(
        f"/api/conversation/actions/{note.assistant_action_id}/undo",
        headers={"Authorization": f"Bearer {create_token(sample_user.id)}"},
    )

    assert response.status_code == 200
    # The task the note created is gone, not moved back to Friday.
    assert await _tasks(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_a_write_on_an_earlier_day_carries_that_day(db, sample_user):
    """A read of an earlier day's entry that applies now (written just before
    midnight, read just after) logs on the entry's day, not the clock's."""
    yesterday = await today(db, sample_user.id) - timedelta(days=1)
    entry = Journal(db, sample_user.id, yesterday)
    await entry.write("Ran 5k before lunch.")

    await entry.read(
        ScriptedLLM(
            _call(
                "fitness__log_workout", log_type="run", journal_source_line="Ran 5k before lunch."
            )
        )
    )

    [log] = (
        (
            await db.execute(
                select(PhysicalFitnessLog).where(PhysicalFitnessLog.user_id == sample_user.id)
            )
        )
        .scalars()
        .all()
    )
    assert log.date == yesterday
