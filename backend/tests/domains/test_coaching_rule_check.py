"""The evening rule check raises one journal prompt (#552, AC13).

The evening job (``generate_daily_with_digest``) checks today's Planning rules
against what happened with one model call. A broken rule becomes one coach
journal prompt; a day every rule held raises none; no applicable rule makes no
call; a re-run adds nothing and calls nothing.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.ai.coaching_digest import generate_daily_with_digest, raise_rule_prompt
from app.ai.rule_check import RuleCheckResult
from app.ai.schemas import DailyReflectionResult
from app.domains.coaching.digest import build_digest, journal_prompts, prompt_question
from app.domains.coaching.digest_models import CoachingDigestItem
from app.domains.coaching.signals import RULE_BROKEN_SIGNAL_KIND
from app.domains.memory.service import remember
from app.domains.planner.models import TimeBlock

# A Tuesday.
DAY = date(2026, 12, 1)


class _FakeLLM:
    """Answers the rule check with a scripted result and the summary with a stub."""

    def __init__(self, rule_result: RuleCheckResult | Exception | None = None) -> None:
        self.rule_result = rule_result or RuleCheckResult()
        self.rule_prompts: list[str] = []
        self.summary_prompts: list[str] = []

    async def complete(self, prompt, response_model=None, system_prompt=None, **_):
        if response_model is RuleCheckResult:
            self.rule_prompts.append(prompt)
            if isinstance(self.rule_result, Exception):
                raise self.rule_result
            return self.rule_result
        assert response_model is DailyReflectionResult
        self.summary_prompts.append(prompt)
        return DailyReflectionResult(narrative="A day.", reflection_question="And tomorrow?")


@pytest.fixture
async def user(db, sample_user):
    sample_user.timezone = "UTC"
    await db.flush()
    return sample_user


async def _rule(db, user, text: str, weekdays: list[int] | None = None, **fields):
    data = {"text": text, "domain": "planning", "kind": "rule", **fields}
    if weekdays is not None:
        data["schedule"] = {"weekdays": weekdays}
    memory = await remember(db, user.id, data)
    return memory


def _meeting(user, hour: int, title: str = "Vendor call") -> TimeBlock:
    start = datetime(DAY.year, DAY.month, DAY.day, hour, 0, tzinfo=UTC)
    return TimeBlock(
        user_id=user.id,
        title=title,
        block_type="meeting",
        source="manual",
        starts_at=start,
        ends_at=start + timedelta(minutes=30),
        status="done",
    )


async def _rule_rows(db, user) -> list[CoachingDigestItem]:
    result = await db.execute(
        select(CoachingDigestItem).where(
            CoachingDigestItem.user_id == user.id,
            CoachingDigestItem.kind == RULE_BROKEN_SIGNAL_KIND,
        )
    )
    return list(result.scalars().all())


async def test_a_broken_rule_raises_one_journal_prompt_quoting_rule_and_fact(db, user):
    rule = await _rule(db, user, "No meetings before 10", weekdays=[0, 1, 2, 3, 4])
    db.add(_meeting(user, 9))
    await db.flush()
    llm = _FakeLLM(RuleCheckResult(broken_rule_id=rule.id, fact="You had a 9:00 call."))

    reflection = await generate_daily_with_digest(db, user.id, DAY, user.name, llm=llm)

    # One model call, and it saw the rule and what happened.
    assert len(llm.rule_prompts) == 1
    assert "No meetings before 10" in llm.rule_prompts[0]
    assert "09:00-09:30 Vendor call" in llm.rule_prompts[0]

    rows = await _rule_rows(db, user)
    assert len(rows) == 1
    question = prompt_question(rows[0])
    assert question == (
        "You had a 9:00 call; your rule says “No meetings before 10”. Worth keeping the rule?"
    )

    # The journal page lists it, and the daily summary narrates it.
    prompts = await journal_prompts(db, user.id, today=DAY)
    assert [p.id for p in prompts if p.kind == RULE_BROKEN_SIGNAL_KIND] == [rows[0].id]
    assert [i["kind"] for i in reflection.digest_items] == [RULE_BROKEN_SIGNAL_KIND]
    assert "No meetings before 10" in llm.summary_prompts[0]


async def test_a_rerun_adds_no_second_prompt_and_makes_no_second_call(db, user):
    rule = await _rule(db, user, "No meetings before 10")
    db.add(_meeting(user, 9))
    await db.flush()
    llm = _FakeLLM(RuleCheckResult(broken_rule_id=rule.id, fact="You had a 9:00 call"))

    await generate_daily_with_digest(db, user.id, DAY, user.name, llm=llm)
    await generate_daily_with_digest(db, user.id, DAY, user.name, llm=llm)

    assert len(llm.rule_prompts) == 1
    assert len(await _rule_rows(db, user)) == 1


async def test_a_day_every_rule_held_raises_nothing(db, user):
    await _rule(db, user, "No meetings before 10")
    db.add(_meeting(user, 11))
    await db.flush()
    llm = _FakeLLM(RuleCheckResult(broken_rule_id=None))

    reflection = await generate_daily_with_digest(db, user.id, DAY, user.name, llm=llm)
    await generate_daily_with_digest(db, user.id, DAY, user.name, llm=llm)

    assert len(llm.rule_prompts) == 1
    assert await _rule_rows(db, user) == []
    assert reflection.digest_items == []


async def test_no_rule_applying_today_makes_no_call(db, user):
    # Saturday and Sunday only; a Planning lesson; a Looked up rule.
    await _rule(db, user, "No calls on weekends", weekdays=[5, 6])
    await _rule(db, user, "I focus better before lunch", kind="lesson")
    await _rule(db, user, "No meetings before 10", domain="looked_up")
    db.add(_meeting(user, 9))
    await db.flush()
    llm = _FakeLLM(RuleCheckResult(broken_rule_id="anything", fact="You had a 9:00 call"))

    await generate_daily_with_digest(db, user.id, DAY, user.name, llm=llm)

    assert llm.rule_prompts == []
    assert await _rule_rows(db, user) == []
    assert len(llm.summary_prompts) == 1


async def test_an_unknown_rule_id_or_missing_fact_raises_nothing(db, user):
    rule = await _rule(db, user, "No meetings before 10")
    await db.flush()

    await generate_daily_with_digest(
        db,
        user.id,
        DAY,
        user.name,
        llm=_FakeLLM(RuleCheckResult(broken_rule_id="not-a-rule", fact="You had a call")),
    )
    await generate_daily_with_digest(
        db,
        user.id,
        DAY + timedelta(days=1),
        user.name,
        llm=_FakeLLM(RuleCheckResult(broken_rule_id=rule.id, fact="   ")),
    )

    assert await _rule_rows(db, user) == []


async def test_a_failed_call_raises_nothing_and_the_summary_is_still_written(db, user):
    await _rule(db, user, "No meetings before 10")
    llm = _FakeLLM(RuntimeError("model down"))

    reflection = await generate_daily_with_digest(db, user.id, DAY, user.name, llm=llm)

    assert reflection.narrative == "A day."
    assert await _rule_rows(db, user) == []


async def test_the_rule_prompt_sits_beside_the_digest_cap(db, user):
    """A rule prompt does not stop the day being built, and is listed first."""
    rule = await _rule(db, user, "No meetings before 10")
    await db.flush()

    llm = _FakeLLM(RuleCheckResult(broken_rule_id=rule.id, fact="You had a 9:00 call"))
    await raise_rule_prompt(db, user.id, DAY, llm=llm)

    signal_rows = [
        CoachingDigestItem(
            user_id=user.id,
            day=DAY - timedelta(days=1),
            kind=f"signal_{n}",
            ref_type="",
            ref_id="",
            statement=f"Signal {n}.",
            question="Worth a look?",
            status="pending",
        )
        for n in range(3)
    ]
    db.add_all(signal_rows)
    await db.flush()

    # Building today still carries yesterday's three pending items.
    items = await build_digest(db, user.id, today=DAY)
    assert sorted(i.kind for i in items if i.carried_from is not None) == [
        "signal_0",
        "signal_1",
        "signal_2",
    ]
    prompts = await journal_prompts(db, user.id, today=DAY)
    assert prompts[0].kind == RULE_BROKEN_SIGNAL_KIND
    assert sorted(p.kind for p in prompts[1:]) == ["signal_0", "signal_1", "signal_2"]


async def test_todays_broken_rule_replaces_a_carried_one(db, user):
    old = await _rule(db, user, "No calls on Mondays")
    new = await _rule(db, user, "No meetings before 10")
    db.add(
        CoachingDigestItem(
            user_id=user.id,
            day=DAY,
            kind=RULE_BROKEN_SIGNAL_KIND,
            ref_type="memory",
            ref_id=old.id,
            statement="You had a Monday call.",
            question="Worth keeping the rule?",
            status="pending",
            carried_from=DAY - timedelta(days=1),
            source="coach",
        )
    )
    db.add(_meeting(user, 9))
    await db.flush()
    llm = _FakeLLM(RuleCheckResult(broken_rule_id=new.id, fact="You had a 9:00 call."))

    await raise_rule_prompt(db, user.id, DAY, llm=llm)

    pending = [row for row in await _rule_rows(db, user) if row.status == "pending"]
    assert [row.ref_id for row in pending] == [new.id]
    prompts = await journal_prompts(db, user.id, today=DAY)
    assert [p.ref_id for p in prompts if p.kind == RULE_BROKEN_SIGNAL_KIND] == [new.id]
