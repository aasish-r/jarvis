"""The model-ranked coach order for the board drawer (#6, round 2).

The model path is one validated LLM call over grounded SOMEDAY facts; every
failure shape falls back to the deterministic whiteboard coach order and
reasons. The endpoint is read-only and owner-scoped.
"""

import json
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.core.models import User
from app.domains.coaching.models import CoachingSignalState
from app.domains.conversation.models import Conversation, Message
from app.domains.notifications.models import Notification
from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.models import Task
from app.domains.tasks.whiteboard import read_whiteboard

DAY = date(2026, 10, 24)


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


class _FakeLLM:
    """Stands in for the configured model; records prompts."""

    def __init__(self, text: str | None = None, error: Exception | None = None):
        self.text = text
        self.error = error
        self.prompts: list[str] = []
        self.calls = 0

    async def complete(self, prompt, system_prompt=None, temperature=None, response_model=None):
        self.calls += 1
        self.prompts.append(prompt)
        if self.error is not None:
            raise self.error
        return self.text


def _use_llm(monkeypatch, llm: _FakeLLM) -> _FakeLLM:
    import app.domains.coaching.board_rank as board_rank

    monkeypatch.setattr(board_rank, "get_llm_client", lambda model=None: llm)
    return llm


async def _task(db, user_id: str, title: str, **fields) -> Task:
    defaults = {"status": "confirmed"}
    defaults.update(fields)
    task = Task(user_id=user_id, title=title, **defaults)
    db.add(task)
    await db.flush()
    return task


async def _rank(client, user_id: str, **body):
    return await client.post("/api/coaching/board/rank", headers=_headers(user_id), json=body)


def _ranking_payload(entries: list[tuple[str, str]]) -> str:
    return json.dumps(
        {"ranking": [{"task_id": task_id, "reason": reason} for task_id, reason in entries]}
    )


async def _fallback(client, db, user_id: str) -> tuple[dict, dict]:
    response = await _rank(client, user_id, date=DAY.isoformat())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "fallback"
    board = await read_whiteboard(db, user_id, day=DAY)
    assert board.coach_order is not None
    expected = [{"task_id": entry.task_id, "reason": entry.reason} for entry in board.coach_order]
    return body, {"ranking": expected}


async def test_the_model_ranks_the_someday_cards_with_one_reason_each(
    client, db, sample_user, monkeypatch
):
    first = await _task(db, sample_user.id, "Reorganise the bookshelf", estimated_minutes=45)
    second = await _task(
        db,
        sample_user.id,
        "Call the dentist",
        due_date=DAY + timedelta(days=2),
        deferred_count=3,
    )
    third = await _task(db, sample_user.id, "Plan the trip", life_area="personal")
    llm = _use_llm(
        monkeypatch,
        _FakeLLM(
            _ranking_payload(
                [
                    (second.id, "Due this week and moved a few times"),
                    (first.id, "A satisfying quick win for a quiet hour"),
                    (third.id, "Worth a little look before it drifts"),
                ]
            )
        ),
    )

    response = await _rank(client, sample_user.id, date=DAY.isoformat())

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["date"] == DAY.isoformat()
    assert body["source"] == "model"
    assert body["ranking"] == [
        {"task_id": second.id, "reason": "Due this week and moved a few times"},
        {"task_id": first.id, "reason": "A satisfying quick win for a quiet hour"},
        {"task_id": third.id, "reason": "Worth a little look before it drifts"},
    ]
    assert body["generated_at"]
    assert llm.calls == 1
    prompt = llm.prompts[0]
    for title in ("Reorganise the bookshelf", "Call the dentist", "Plan the trip"):
        assert title in prompt
    assert "parked_days" in prompt


@pytest.mark.parametrize("error", [ValueError("boom"), RuntimeError("model down")])
async def test_an_llm_exception_falls_back_to_the_deterministic_order(
    client, db, sample_user, monkeypatch, error
):
    await _task(db, sample_user.id, "Parked card", created_at=datetime(2026, 9, 1, 12, 0, 0))
    await _task(db, sample_user.id, "Moved card", deferred_count=4)
    _use_llm(monkeypatch, _FakeLLM(error=error))

    body, expected = await _fallback(client, db, sample_user.id)

    assert body["ranking"] == expected["ranking"]
    assert all(reason for reason in (item["reason"] for item in body["ranking"]))


@pytest.mark.parametrize(
    "text",
    [
        "not json at all",
        '{"ranking": []}',
        '{"ranking": [{"task_id": "unknown", "reason": "x"}]}',
        '{"ranking": [{"task_id": "T1", "reason": ""}]}',
        '{"ranking": [{"task_id": "T1", "reason": "x"}, {"task_id": "T1", "reason": "y"}]}',
        "[]",
    ],
)
async def test_malformed_or_incomplete_rankings_fall_back(
    client, db, sample_user, monkeypatch, text
):
    await _task(db, sample_user.id, "One")
    await _task(db, sample_user.id, "Two")
    _use_llm(monkeypatch, _FakeLLM(text))

    body, expected = await _fallback(client, db, sample_user.id)

    assert body["ranking"] == expected["ranking"]


async def test_a_missing_or_extra_card_falls_back(client, db, sample_user, monkeypatch):
    one = await _task(db, sample_user.id, "One")
    two = await _task(db, sample_user.id, "Two")
    _use_llm(monkeypatch, _FakeLLM(_ranking_payload([(one.id, "first")])))

    body, expected = await _fallback(client, db, sample_user.id)

    assert body["ranking"] == expected["ranking"]
    assert {item["task_id"] for item in body["ranking"]} == {one.id, two.id}


async def test_an_empty_backlog_returns_an_empty_fallback_without_calling_the_model(
    client, db, sample_user, monkeypatch
):
    llm = _use_llm(monkeypatch, _FakeLLM(text="{}"))

    response = await _rank(client, sample_user.id, date=DAY.isoformat())

    assert response.status_code == 200
    assert response.json()["source"] == "fallback"
    assert response.json()["ranking"] == []
    assert llm.calls == 0


async def test_ranking_is_owner_scoped_and_writes_nothing(client, db, sample_user, monkeypatch):
    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    mine = await _task(db, sample_user.id, "Mine")
    theirs = await _task(db, other.id, "Theirs")
    before = (mine.status, mine.scheduled_date, mine.deferred_count, mine.updated_at)
    _use_llm(monkeypatch, _FakeLLM(_ranking_payload([(mine.id, "Your own card")])))

    response = await _rank(client, sample_user.id, date=DAY.isoformat())

    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["task_id"] for item in body["ranking"]] == [mine.id]
    assert all(item["task_id"] != theirs.id for item in body["ranking"])

    await db.refresh(mine)
    assert (mine.status, mine.scheduled_date, mine.deferred_count, mine.updated_at) == before
    assert not db.new and not db.dirty
    assert (await db.execute(select(TaskEvent))).scalars().all() == []
    assert (await db.execute(select(CoachingSignalState))).scalars().all() == []
    assert (await db.execute(select(Notification))).scalars().all() == []
    assert (await db.execute(select(Conversation))).scalars().all() == []
    assert (await db.execute(select(Message))).scalars().all() == []


async def test_a_second_users_cards_never_appear(client, db, sample_user, monkeypatch):
    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    theirs = await _task(db, other.id, "Not yours")
    mine = await _task(db, sample_user.id, "Mine")
    _use_llm(monkeypatch, _FakeLLM(_ranking_payload([(mine.id, "Yours")])))

    body = (await _rank(client, sample_user.id, date=DAY.isoformat())).json()
    other_body = (await _rank(client, other.id, date=DAY.isoformat())).json()

    assert [item["task_id"] for item in body["ranking"]] == [mine.id]
    assert body["source"] == "model"
    # The same fake replies with a foreign id for the second user, so their
    # validated answer falls back to their own card only.
    assert [item["task_id"] for item in other_body["ranking"]] == [theirs.id]
    assert other_body["source"] == "fallback"


async def test_a_markdown_fenced_model_answer_is_accepted(client, db, sample_user, monkeypatch):
    first = await _task(db, sample_user.id, "Reorganise the bookshelf")
    second = await _task(db, sample_user.id, "Call the dentist")
    fenced = (
        "```json\n" + _ranking_payload([(second.id, "Due soon"), (first.id, "Quiet")]) + "\n```"
    )
    _use_llm(monkeypatch, _FakeLLM(fenced))

    response = await _rank(client, sample_user.id, date=DAY.isoformat())

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "model"
    assert [item["task_id"] for item in body["ranking"]] == [second.id, first.id]
