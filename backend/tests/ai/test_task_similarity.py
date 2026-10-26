"""The semantic duplicate check every task-creation path shares.

The judge is injected, so these tests prove the candidate selection, the
validation of the model's answer, and the outage fallback without an LLM. The
call-site behaviour (409 / needs_clarification) lives in
``test_task_duplicate_guard.py``.
"""

from datetime import UTC, datetime, timedelta

from app.ai.schemas import SimilarTaskJudgement, SimilarTaskMatch
from app.ai.task_similarity import find_similar_tasks
from app.domains.tasks.models import Task


class _FakeJudge:
    def __init__(self, result: SimilarTaskJudgement | None = None, error: Exception | None = None):
        self.result = result or SimilarTaskJudgement()
        self.error = error
        self.prompts: list[str] = []

    async def complete(
        self,
        prompt,
        response_model=None,
        system_prompt=None,
        temperature=None,
    ):
        self.prompts.append(prompt)
        if self.error is not None:
            raise self.error
        return self.result


async def _add_task(db, user_id: str, title: str, **overrides) -> Task:
    task = Task(user_id=user_id, title=title, **overrides)
    db.add(task)
    await db.flush()
    return task


async def test_no_candidates_skips_the_model(db, sample_user):
    judge = _FakeJudge(error=AssertionError("the judge must not be called"))

    matches = await find_similar_tasks(db, sample_user.id, title="Finalise maid", llm=judge)

    assert matches == []
    assert judge.prompts == []


async def test_active_task_is_surfaced_when_the_judge_says_same(db, sample_user):
    existing = await _add_task(db, sample_user.id, "Finalise maid", status="confirmed")
    judge = _FakeJudge(
        SimilarTaskJudgement(matches=[SimilarTaskMatch(task_id=existing.id, confidence=0.92)])
    )

    matches = await find_similar_tasks(db, sample_user.id, title="Finish the maid work", llm=judge)

    assert [(m.id, m.reference_number, m.status) for m in matches] == [
        (existing.id, existing.reference_number, "confirmed")
    ]
    assert "Finalise maid" in judge.prompts[0]


async def test_low_confidence_is_not_a_match(db, sample_user):
    existing = await _add_task(db, sample_user.id, "Finalise maid", status="confirmed")
    judge = _FakeJudge(
        SimilarTaskJudgement(matches=[SimilarTaskMatch(task_id=existing.id, confidence=0.3)])
    )

    assert await find_similar_tasks(db, sample_user.id, title="Finalise maid", llm=judge) == []


async def test_hallucinated_ids_are_dropped(db, sample_user):
    await _add_task(db, sample_user.id, "Finalise maid", status="confirmed")
    judge = _FakeJudge(
        SimilarTaskJudgement(matches=[SimilarTaskMatch(task_id="does-not-exist", confidence=0.99)])
    )

    assert await find_similar_tasks(db, sample_user.id, title="Finalise maid", llm=judge) == []


async def test_recently_completed_task_is_a_candidate(db, sample_user):
    done = await _add_task(
        db,
        sample_user.id,
        "Deep clean kitchen",
        status="done",
        completed_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(days=3),
    )
    judge = _FakeJudge(
        SimilarTaskJudgement(matches=[SimilarTaskMatch(task_id=done.id, confidence=0.9)])
    )

    matches = await find_similar_tasks(db, sample_user.id, title="Clean the kitchen", llm=judge)

    assert [m.id for m in matches] == [done.id]


async def test_long_completed_task_is_not_a_candidate(db, sample_user):
    await _add_task(
        db,
        sample_user.id,
        "Deep clean kitchen",
        status="done",
        completed_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(days=40),
    )
    judge = _FakeJudge(error=AssertionError("an old done task must not reach the model"))

    assert await find_similar_tasks(db, sample_user.id, title="Clean the kitchen", llm=judge) == []
    assert judge.prompts == []


async def test_deleted_task_is_never_a_candidate(db, sample_user):
    await _add_task(
        db,
        sample_user.id,
        "Finalise maid",
        status="confirmed",
        deleted_at=datetime.now(UTC).replace(tzinfo=None),
    )
    judge = _FakeJudge(error=AssertionError("deleted tasks must be excluded"))

    assert await find_similar_tasks(db, sample_user.id, title="Finalise maid", llm=judge) == []


async def test_judge_outage_falls_back_to_an_exact_title_match(db, sample_user):
    existing = await _add_task(db, sample_user.id, "Finalise maid", status="confirmed")
    judge = _FakeJudge(error=RuntimeError("model down"))

    matches = await find_similar_tasks(db, sample_user.id, title="finalise  MAID", llm=judge)

    assert [m.id for m in matches] == [existing.id]


async def test_judge_outage_with_no_obvious_match_does_not_block_creation(db, sample_user):
    await _add_task(db, sample_user.id, "Finalise maid", status="confirmed")
    judge = _FakeJudge(error=RuntimeError("model down"))

    matches = await find_similar_tasks(db, sample_user.id, title="Buy paint", llm=judge)

    assert matches == []


async def test_matches_prefer_active_tasks(db, sample_user):
    done = await _add_task(
        db,
        sample_user.id,
        "Finalise maid",
        status="done",
        completed_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(days=2),
    )
    active = await _add_task(db, sample_user.id, "Finish maid", status="confirmed")
    judge = _FakeJudge(
        SimilarTaskJudgement(
            matches=[
                SimilarTaskMatch(task_id=done.id, confidence=0.95),
                SimilarTaskMatch(task_id=active.id, confidence=0.80),
            ]
        )
    )

    matches = await find_similar_tasks(db, sample_user.id, title="Maid finalise", llm=judge)

    assert [m.id for m in matches] == [active.id, done.id]
