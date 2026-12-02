"""#555 T10: the Assistant logs a condition episode (AC24, AC26, ADR-0062).

Every test drives a real ``/api/conversation/turn`` with a scripted model, so the
trust spine, the receipt, the Effect and the undo route are the real ones. Only
the quick-add similarity judgment (an LLM call) is replaced, at the seam
``app.domains.health.occurrences.assess_health_similarity``.
"""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.ai.assistant import get_assistant_llm
from app.ai.llm import ChatChunk, ToolCall
from app.core.auth.service import create_token
from app.core.models import User
from app.core.time import today as local_today
from app.domains.health.models import (
    HealthIssue,
    HealthIssueMerge,
    HealthOccurrence,
    HealthProfileAccess,
)
from app.domains.health.schemas import HealthIssueMatchDecision


class ScriptedLLM:
    """Calls ``health__log_episode`` once per argument set, then answers.

    Keeps the tool results it was shown, so a test can read what the model saw.
    """

    def __init__(self, *calls: dict):
        self.calls = list(calls)
        self.steps = 0
        self.seen: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.steps += 1
        if self.steps > 1:
            self.seen.append(json.dumps(messages, default=str))
        if self.calls:
            yield ChatChunk(
                tool_call=ToolCall(
                    id=f"c{self.steps}", name="health__log_episode", arguments=self.calls.pop(0)
                )
            )
        else:
            yield ChatChunk(text="Noted.")


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


def _returning(llm):
    def provide():
        return llm

    return provide


async def _turn(client, user_id: str, llm: ScriptedLLM, message: str = "my back hurt"):
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = _returning(llm)
    response = await client.post(
        "/api/conversation/turn", headers=_headers(user_id), json={"message": message}
    )
    assert response.status_code == 200
    return response


async def _actions(client, user_id: str) -> list[dict]:
    conversation = await client.get("/api/conversation", headers=_headers(user_id))
    return [a for m in conversation.json()["messages"] for a in m["actions"]]


async def _issues(db, user_id: str) -> list[HealthIssue]:
    return list(
        (await db.execute(select(HealthIssue).where(HealthIssue.user_id == user_id)))
        .scalars()
        .all()
    )


async def _occurrences(db, user_id: str) -> list[HealthOccurrence]:
    return list(
        (await db.execute(select(HealthOccurrence).where(HealthOccurrence.user_id == user_id)))
        .scalars()
        .all()
    )


async def _issue(db, user_id: str, name: str) -> HealthIssue:
    issue = HealthIssue(
        user_id=user_id,
        domain="physical",
        display_name=name,
        normalized_name=name.casefold(),
        primary_category="Pain",
    )
    db.add(issue)
    await db.flush()
    return issue


def _judge(action: str, candidate: HealthIssue | None = None):
    async def judge(db, user_id, domain, issue_name, **_):
        return HealthIssueMatchDecision(
            action=action, candidate_issue_id=candidate.id if candidate else None
        )

    return judge


@pytest.mark.asyncio
async def test_an_episode_lands_on_the_matching_open_condition(client, db, sample_user):
    """AC24: exact match, receipt names condition and day, Effect, Undo."""
    back = await _issue(db, sample_user.id, "Back pain")
    today = await local_today(db, sample_user.id)

    response = await _turn(
        client,
        sample_user.id,
        ScriptedLLM({"condition": "back pain", "domain": "physical", "severity": 6}),
    )

    occurrences = await _occurrences(db, sample_user.id)
    assert [(o.issue_id, o.start_date, o.severity) for o in occurrences] == [(back.id, today, 6)]
    assert len(await _issues(db, sample_user.id)) == 1
    # The Health page's condition card refreshes from the declared `health` Effect.
    assert '"data_changed"' in response.text and '"health"' in response.text
    [action] = await _actions(client, sample_user.id)
    assert action["capability_name"] == "health.log_episode"
    assert "Back pain" in action["label"]
    assert f"for today, {today:%a %b} {today.day}" in action["label"]
    assert action["undoable"] is True

    undo = await client.post(
        f"/api/conversation/actions/{action['id']}/undo", headers=_headers(sample_user.id)
    )
    assert undo.status_code == 200
    assert await _occurrences(db, sample_user.id) == []
    # The condition existed before the call, so undo keeps it.
    assert [i.id for i in await _issues(db, sample_user.id)] == [back.id]


@pytest.mark.asyncio
async def test_a_new_condition_is_created_and_undo_removes_it(client, db, sample_user, monkeypatch):
    """AC24: no match creates the condition; undo deletes both episode and condition."""
    monkeypatch.setattr(
        "app.domains.health.occurrences.assess_health_similarity", _judge("separate")
    )
    yesterday = await local_today(db, sample_user.id) - timedelta(days=1)

    await _turn(
        client,
        sample_user.id,
        ScriptedLLM({"condition": "Migraine", "domain": "physical", "date": yesterday.isoformat()}),
    )

    [issue] = await _issues(db, sample_user.id)
    assert issue.display_name == "Migraine" and issue.status == "open"
    assert [o.start_date for o in await _occurrences(db, sample_user.id)] == [yesterday]
    [action] = await _actions(client, sample_user.id)
    assert "Migraine" in action["label"]
    assert f"for yesterday, {yesterday:%a %b} {yesterday.day}" in action["label"]

    undo = await client.post(
        f"/api/conversation/actions/{action['id']}/undo", headers=_headers(sample_user.id)
    )
    assert undo.status_code == 200
    assert await _occurrences(db, sample_user.id) == []
    assert await _issues(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_a_close_name_records_nothing_and_the_follow_up_records_it(
    client, db, sample_user, monkeypatch
):
    """AC24: a review candidate asks the owner; issue_id or "separate" then records."""
    back = await _issue(db, sample_user.id, "Lower back pain")
    monkeypatch.setattr(
        "app.domains.health.occurrences.assess_health_similarity", _judge("review", back)
    )

    llm = ScriptedLLM({"condition": "back ache", "domain": "physical"})
    await _turn(client, sample_user.id, llm)

    assert await _occurrences(db, sample_user.id) == []
    assert await _actions(client, sample_user.id) == []
    shown = "".join(llm.seen)
    assert "Lower back pain" in shown and back.id in shown and '\\"recorded\\": false' in shown

    # "Yes, it's that one."
    await _turn(
        client,
        sample_user.id,
        ScriptedLLM({"condition": "back ache", "domain": "physical", "issue_id": back.id}),
        message="yes, that one",
    )
    assert [o.issue_id for o in await _occurrences(db, sample_user.id)] == [back.id]

    # "No, it's a new one."
    await _turn(
        client,
        sample_user.id,
        ScriptedLLM(
            {"condition": "back ache", "domain": "physical", "merge_resolution": "separate"}
        ),
        message="no, a new one",
    )
    names = sorted(i.display_name for i in await _issues(db, sample_user.id))
    assert names == ["Lower back pain", "back ache"]
    assert len(await _occurrences(db, sample_user.id)) == 2


@pytest.mark.asyncio
async def test_undo_of_an_auto_merged_episode_restores_the_record(
    client, db, sample_user, monkeypatch
):
    """An auto-merge files the episode under the existing condition; undo reverses it all."""
    back = await _issue(db, sample_user.id, "Back pain")
    monkeypatch.setattr(
        "app.domains.health.occurrences.assess_health_similarity", _judge("auto_merge", back)
    )

    await _turn(
        client, sample_user.id, ScriptedLLM({"condition": "backache", "domain": "physical"})
    )
    [action] = await _actions(client, sample_user.id)
    assert "Back pain" in action["label"]

    undo = await client.post(
        f"/api/conversation/actions/{action['id']}/undo", headers=_headers(sample_user.id)
    )
    assert undo.status_code == 200
    assert await _occurrences(db, sample_user.id) == []
    issues = await _issues(db, sample_user.id)
    assert [(i.id, i.display_name, i.merged_into_id) for i in issues] == [
        (back.id, "Back pain", None)
    ]
    merges = (await db.execute(select(HealthIssueMerge))).scalars().all()
    assert list(merges) == []


@pytest.mark.asyncio
async def test_a_shared_viewer_logs_only_to_their_own_record(client, db, sample_user, monkeypatch):
    """AC26: chatting as a member of another profile never writes to that profile."""
    monkeypatch.setattr(
        "app.domains.health.occurrences.assess_health_similarity", _judge("separate")
    )
    viewer = User(email="viewer@e.com", password_hash="x", name="V")
    db.add(viewer)
    await db.flush()
    db.add(
        HealthProfileAccess(
            owner_user_id=sample_user.id,
            member_user_id=viewer.id,
            role="manager",
            status="active",
        )
    )
    owners_back = await _issue(db, sample_user.id, "Back pain")

    await _turn(client, viewer.id, ScriptedLLM({"condition": "Back pain", "domain": "physical"}))
    # Even naming the owner's condition by id cannot reach it.
    llm = ScriptedLLM({"condition": "Back pain", "domain": "physical", "issue_id": owners_back.id})
    await _turn(client, viewer.id, llm)

    assert await _occurrences(db, sample_user.id) == []
    assert [i.id for i in await _issues(db, sample_user.id)] == [owners_back.id]
    [own] = await _issues(db, viewer.id)
    assert own.display_name == "Back pain"
    assert [o.issue_id for o in await _occurrences(db, viewer.id)] == [own.id]
    assert len(await _actions(client, viewer.id)) == 1


@pytest.mark.asyncio
async def test_the_first_episode_offers_the_report_tip(client, db, sample_user):
    """#555: the episode_report reply tip rides the first logged episode only."""
    await _issue(db, sample_user.id, "Back pain")
    first = ScriptedLLM({"condition": "Back pain", "domain": "physical"})
    await _turn(client, sample_user.id, first)
    second = ScriptedLLM({"condition": "Back pain", "domain": "physical"})
    await _turn(client, sample_user.id, second)

    assert "tip_you_may_add" in "".join(first.seen)
    assert "tip_you_may_add" not in "".join(second.seen)


async def _undo(client, user_id: str, action: dict):
    return await client.post(
        f"/api/conversation/actions/{action['id']}/undo", headers=_headers(user_id)
    )


@pytest.mark.asyncio
async def test_undo_after_a_later_auto_merge_does_not_crash(client, db, sample_user, monkeypatch):
    """Two auto-merges into one condition: undoing the older one still removes its episode."""
    back = await _issue(db, sample_user.id, "Back pain")
    monkeypatch.setattr(
        "app.domains.health.occurrences.assess_health_similarity", _judge("auto_merge", back)
    )
    await _turn(
        client, sample_user.id, ScriptedLLM({"condition": "backache", "domain": "physical"})
    )
    await _turn(
        client, sample_user.id, ScriptedLLM({"condition": "sore back", "domain": "physical"})
    )
    first, second = await _actions(client, sample_user.id)

    undo = await _undo(client, sample_user.id, first)

    assert undo.status_code == 200
    remaining = await _occurrences(db, sample_user.id)
    assert len(remaining) == 1
    assert {i.display_name for i in await _issues(db, sample_user.id) if not i.merged_into_id} == {
        "Back pain"
    }


@pytest.mark.asyncio
async def test_undo_keeps_an_episode_whose_condition_was_merged_since(
    client, db, sample_user, monkeypatch
):
    """Like journal undo: an episode now behind a merged condition is kept, not an error."""
    monkeypatch.setattr(
        "app.domains.health.occurrences.assess_health_similarity", _judge("separate")
    )
    await _turn(
        client, sample_user.id, ScriptedLLM({"condition": "Migraine", "domain": "physical"})
    )
    [action] = await _actions(client, sample_user.id)
    [migraine] = await _issues(db, sample_user.id)
    headache = await _issue(db, sample_user.id, "Headache")
    from app.domains.health.merges import merge_issues

    await merge_issues(db, sample_user.id, migraine.id, headache.id, "Headache", "Pain")
    await db.commit()

    undo = await _undo(client, sample_user.id, action)

    assert undo.status_code < 500
    assert len(await _occurrences(db, sample_user.id)) == 1


@pytest.mark.asyncio
async def test_undo_removes_a_created_condition_whose_episode_was_deleted(
    client, db, sample_user, monkeypatch
):
    """The page deleted the episode first; undo still removes the empty new condition."""
    monkeypatch.setattr(
        "app.domains.health.occurrences.assess_health_similarity", _judge("separate")
    )
    await _turn(client, sample_user.id, ScriptedLLM({"condition": "Rash", "domain": "physical"}))
    [action] = await _actions(client, sample_user.id)
    [episode] = await _occurrences(db, sample_user.id)
    deleted = await client.delete(
        f"/api/health/occurrences/{episode.id}", headers=_headers(sample_user.id)
    )
    assert deleted.status_code in (200, 204)

    await _undo(client, sample_user.id, action)

    assert await _issues(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_a_review_answer_takes_the_domain_from_the_named_condition(
    client, db, sample_user, monkeypatch
):
    """The model guessed the wrong domain for the candidate it was offered; it still logs."""
    anxiety = HealthIssue(
        user_id=sample_user.id,
        domain="mental",
        display_name="Anxiety",
        normalized_name="anxiety",
        primary_category="Mood",
    )
    db.add(anxiety)
    await db.commit()

    await _turn(
        client,
        sample_user.id,
        ScriptedLLM({"condition": "Anxiety", "domain": "physical", "issue_id": anxiety.id}),
    )

    [episode] = await _occurrences(db, sample_user.id)
    assert episode.issue_id == anxiety.id
