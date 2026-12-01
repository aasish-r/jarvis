"""The semantic duplicate check every task-creation path shares.

The judge is injected, so these tests prove the candidate selection, the
validation of the model's answer, and the outage fallback without an LLM. The
call-site behaviour (409 / needs_clarification) lives in
``test_task_duplicate_guard.py``.
"""

from datetime import UTC, datetime, timedelta

from app.ai.schemas import SimilarTaskJudgement, SimilarTaskMatch
from app.ai.task_similarity import find_similar_tasks
from app.core.time import today as user_today
from app.domains.tasks.models import Task
from app.domains.tasks.service import create_task_with_repeat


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


# --- Repeating series with no open row (2026-11-03: "Pay for car cleaning" ×5) --


async def _future_weekly(db, user_id: str, title: str, days_ahead: int = 3):
    """A weekly rule whose first day is still ahead: the anchor exists, no row does."""
    first = await user_today(db, user_id) + timedelta(days=days_ahead)
    task, series = await create_task_with_repeat(
        db, user_id, {"title": title}, {"freq": "weekly", "weekdays": [first.weekday()]}
    )
    assert task is None
    return series, first


async def test_future_start_series_is_an_open_candidate(db, sample_user):
    series, first = await _future_weekly(db, sample_user.id, "Pay for car cleaning")
    judge = _FakeJudge(
        SimilarTaskJudgement(matches=[SimilarTaskMatch(task_id=series.id, confidence=0.95)])
    )

    matches = await find_similar_tasks(db, sample_user.id, title="Pay for car cleaning", llm=judge)

    assert [(m.id, m.series_id, m.reference_number) for m in matches] == [
        (series.id, series.id, None)
    ]
    assert matches[0].status == "scheduled"
    assert matches[0].scheduled_date == first
    assert "Pay for car cleaning" in judge.prompts[0]


async def test_judge_outage_still_finds_a_future_start_series(db, sample_user):
    series, _first = await _future_weekly(db, sample_user.id, "Pay for car cleaning")

    matches = await find_similar_tasks(
        db, sample_user.id, title="pay for car cleaning", llm=_FakeJudge(error=RuntimeError())
    )

    assert [m.series_id for m in matches] == [series.id]


async def test_series_with_an_open_row_is_represented_by_that_row_only(db, sample_user):
    task, series = await create_task_with_repeat(
        db, sample_user.id, {"title": "Meditate"}, {"freq": "daily"}
    )
    assert task is not None
    judge = _FakeJudge(error=RuntimeError("model down"))

    matches = await find_similar_tasks(db, sample_user.id, title="Meditate", llm=judge)

    assert [(m.id, m.reference_number) for m in matches] == [(task.id, task.reference_number)]


async def test_series_whose_today_is_crossed_off_is_still_open(db, sample_user):
    task, series = await create_task_with_repeat(
        db, sample_user.id, {"title": "Meditate"}, {"freq": "daily"}
    )
    task.status = "done"
    task.completed_at = datetime.now(UTC).replace(tzinfo=None)
    await db.flush()
    judge = _FakeJudge(error=RuntimeError("model down"))

    matches = await find_similar_tasks(db, sample_user.id, title="Meditate", llm=judge)

    by_kind = {("series" if m.reference_number is None else "row"): m for m in matches}
    assert by_kind["series"].id == series.id
    assert by_kind["series"].status == "scheduled"
    assert by_kind["row"].status == "done"


async def test_stopped_series_is_not_a_candidate(db, sample_user):
    series, _first = await _future_weekly(db, sample_user.id, "Pay for car cleaning")
    series.ended_at = datetime.now(UTC).replace(tzinfo=None)
    await db.flush()
    judge = _FakeJudge(error=AssertionError("a stopped series must not reach the model"))

    assert (
        await find_similar_tasks(db, sample_user.id, title="Pay for car cleaning", llm=judge) == []
    )


async def test_quota_series_is_a_candidate_without_a_day(db, sample_user):
    _task, series = await create_task_with_repeat(
        db,
        sample_user.id,
        {"title": "Work out"},
        {"cadence": "quota", "period": "week", "target_count": 3},
    )
    judge = _FakeJudge(error=RuntimeError("model down"))

    matches = await find_similar_tasks(db, sample_user.id, title="Work out", llm=judge)

    assert [(m.series_id, m.scheduled_date) for m in matches] == [(series.id, None)]
