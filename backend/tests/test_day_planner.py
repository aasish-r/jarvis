"""Unit tests for the day planner validator (Phase 11, Plan 01).

Tests cover all four hard constraints from D-06:
  (a) GCal overlap rejection
  (b) Block mutual overlap rejection (except parallel tasks)
  (c) Day boundary violations
  (d) Hard guideline violations

Plus: soft guideline warnings do NOT reject the plan.
"""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.day_planner import DayPlanner, _get_recent_feedback
from app.ai.llm import LiteLLMClient
from app.ai.schemas import ProposedBlock, ProposedDayPlan, SkippedTask
from app.domains.audit.models import AiAuditLog
from app.domains.planner.schemas import DayPlan, GuidelineProgressOut, RuleProgress
from app.domains.planner.validator import validate_proposed_plan


def _make_plan(
    blocks: list[ProposedBlock], skipped: list[SkippedTask] | None = None
) -> ProposedDayPlan:
    return ProposedDayPlan(
        blocks=blocks,
        skipped_tasks=skipped or [],
        plan_summary="Test plan",
    )


def _make_block(
    starts_at: str = "09:00",
    ends_at: str = "10:00",
    block_type: str = "task",
    task_ids: list[str] | None = None,
    reasoning: str = "test",
    is_existing_move: bool = False,
) -> ProposedBlock:
    return ProposedBlock(
        starts_at=starts_at,
        ends_at=ends_at,
        block_type=block_type,
        task_ids=task_ids or [],
        reasoning=reasoning,
        is_existing_move=is_existing_move,
    )


def _make_guideline(
    guideline_id: str = "g1",
    is_hard: bool = True,
    rule_type: str = "no_meetings_before",
    start_time: str | None = None,
    end_time: str | None = None,
) -> GuidelineProgressOut:
    return GuidelineProgressOut(
        guideline_id=guideline_id,
        kind="rule",
        is_hard=is_hard,
        dow_applies_today=True,
        rule=RuleProgress(type=rule_type, start_time=start_time, end_time=end_time),
    )


class TestValidatorValidPlan:
    def test_valid_plan_passes(self):
        """Non-overlapping blocks within day bounds, no guideline violations."""
        plan = _make_plan(
            blocks=[
                _make_block("09:00", "10:00"),
                _make_block("10:00", "11:30"),
                _make_block("14:00", "15:00"),
            ]
        )
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=[],
            guidelines=[],
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is True
        assert result.hard_violations == []
        assert result.soft_warnings == []


class TestValidatorGcalOverlap:
    def test_gcal_overlap_rejected(self):
        """Proposed block 14:00-15:00 overlaps GCal event 14:30-15:30."""
        plan = _make_plan(blocks=[_make_block("14:00", "15:00")])
        gcal_events = [
            {"summary": "Standup", "start": "2026-05-26T14:30:00", "end": "2026-05-26T15:30:00"}
        ]
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=gcal_events,
            guidelines=[],
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is False
        assert len(result.hard_violations) == 1
        assert result.hard_violations[0].constraint == "gcal_overlap"
        assert result.hard_violations[0].block_index == 0

    def test_all_day_event_not_overlap(self):
        """All-day GCal events should be ignored by overlap check."""
        plan = _make_plan(blocks=[_make_block("09:00", "10:00")])
        gcal_events = [
            {"summary": "Holiday", "all_day": True, "start": "2026-05-26", "end": "2026-05-27"}
        ]
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=gcal_events,
            guidelines=[],
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is True


class TestValidatorBlockOverlap:
    def test_block_mutual_overlap_rejected(self):
        """Two proposed blocks 09:00-10:00 and 09:30-10:30 with different task_ids."""
        plan = _make_plan(
            blocks=[
                _make_block("09:00", "10:00", task_ids=["t1"]),
                _make_block("09:30", "10:30", task_ids=["t2"]),
            ]
        )
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=[],
            guidelines=[],
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is False
        assert len(result.hard_violations) == 1
        assert result.hard_violations[0].constraint == "block_overlap"

    def test_parallel_tasks_overlap_allowed(self):
        """Two proposed blocks at same time sharing a task_id -> valid (parallel tasks)."""
        plan = _make_plan(
            blocks=[
                _make_block("09:00", "10:00", task_ids=["shared_task"]),
                _make_block("09:00", "10:00", task_ids=["shared_task", "other"]),
            ]
        )
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=[],
            guidelines=[],
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is True
        assert result.hard_violations == []


class TestValidatorDayBoundary:
    def test_day_boundary_violated_before_start(self):
        """Block before day_start_time -> rejected."""
        plan = _make_plan(blocks=[_make_block("07:00", "08:00")])
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=[],
            guidelines=[],
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is False
        assert any(v.constraint == "day_boundary" for v in result.hard_violations)

    def test_day_boundary_violated_after_end(self):
        """Block after day_end_time -> rejected."""
        plan = _make_plan(blocks=[_make_block("21:00", "23:00")])
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=[],
            guidelines=[],
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is False
        assert any(v.constraint == "day_boundary" for v in result.hard_violations)


class TestValidatorGuidelines:
    def test_hard_guideline_violation(self):
        """Block at 08:00 with a hard 'no_meetings_before 09:00' guideline -> rejected."""
        plan = _make_plan(blocks=[_make_block("08:00", "09:00")])
        guidelines = [
            _make_guideline(is_hard=True, rule_type="no_meetings_before", end_time="09:00")
        ]
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=[],
            guidelines=guidelines,
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is False
        assert len(result.hard_violations) == 1
        assert result.hard_violations[0].constraint == "hard_guideline"

    def test_soft_guideline_warning_only(self):
        """Same scenario but guideline is_hard=False -> valid with soft_warnings."""
        plan = _make_plan(blocks=[_make_block("08:00", "09:00")])
        guidelines = [
            _make_guideline(is_hard=False, rule_type="no_meetings_before", end_time="09:00")
        ]
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=[],
            guidelines=guidelines,
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is True
        assert len(result.soft_warnings) == 1
        assert result.soft_warnings[0].guideline_id == "g1"

    def test_no_meetings_after_violation(self):
        """Block at 21:00 with a hard 'no_meetings_after 20:00' guideline -> rejected."""
        plan = _make_plan(blocks=[_make_block("21:00", "22:00")])
        guidelines = [
            _make_guideline(is_hard=True, rule_type="no_meetings_after", start_time="20:00")
        ]
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=[],
            guidelines=guidelines,
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is False
        assert result.hard_violations[0].constraint == "hard_guideline"

    def test_protect_block_violation(self):
        """Block overlapping a protected window with hard guideline -> rejected."""
        plan = _make_plan(blocks=[_make_block("12:00", "13:00")])
        guidelines = [
            _make_guideline(
                is_hard=True, rule_type="protect_block", start_time="11:30", end_time="12:30"
            )
        ]
        result = validate_proposed_plan(
            proposed=plan,
            gcal_events=[],
            guidelines=guidelines,
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is False
        assert result.hard_violations[0].constraint == "hard_guideline"


class TestDayPlannerLifeAreaFallback:
    async def test_generate_derives_missing_block_life_area_from_linked_task(self):
        day_plan = SimpleNamespace(
            date=date(2026, 5, 20),
            scheduled_blocks=[],
            gcal_events=[],
            unscheduled_tasks=[
                SimpleNamespace(
                    id="task-1",
                    title="Research taxes",
                    priority=2,
                    estimated_minutes=60,
                    effort_category="deep_work",
                    due_date=None,
                    goal_id=None,
                    life_area="work",
                )
            ],
            guidelines=[],
        )
        proposed = ProposedDayPlan(
            blocks=[
                ProposedBlock(
                    starts_at="09:00",
                    ends_at="10:00",
                    block_type="task",
                    effort_category="deep_work",
                    task_ids=["task-1"],
                    reasoning="Morning focus",
                )
            ],
            skipped_tasks=[],
            plan_summary="Test plan",
        )
        llm = LiteLLMClient(model="test", api_key="test")
        llm.complete = AsyncMock(return_value=proposed)
        planner = DayPlanner(llm)

        with (
            patch("app.ai.day_planner._get_recent_sleep", new=AsyncMock(return_value=None)),
            patch("app.ai.day_planner._get_recent_feedback", new=AsyncMock(return_value=None)),
            patch("app.ai.day_planner._get_active_learnings_context", new=AsyncMock(return_value=None)),
            patch("app.ai.day_planner.log_llm_call", new=AsyncMock()),
        ):
            result = await planner.generate(db=AsyncMock(), user_id="u-1", day_plan=day_plan)

        assert result["error"] is False
        assert result["proposal"]["blocks"][0]["life_area"] == "work"


@pytest.mark.asyncio
async def test_day_planner_prompt_includes_only_day_relevant_active_learnings(
    monkeypatch, db, sample_user
):
    captured = {}

    async def fake_context(db, user_id, limit=None):
        return [
            {
                "id": "learn-1",
                "title": "Don't put a high bar to start",
                "lesson": "A 30 minute start is still useful momentum.",
                "trigger_pattern": "Waiting for a perfect 1 hour session.",
                "reframe": "Starting small beats skipping.",
                "jarvis_reminder": "Suggest a shorter recovery block.",
                "recent_evidence": [],
            },
            {
                "id": "learn-2",
                "title": "Plan dinner before the grocery run",
                "lesson": "List ingredients before leaving.",
                "trigger_pattern": "Forgetting pantry basics.",
                "reframe": "Do a quick kitchen check first.",
                "jarvis_reminder": "Bundle groceries with meal prep.",
                "recent_evidence": [],
            }
        ]

    async def fake_complete(prompt, response_model, system_prompt=None, temperature=0.3):
        captured["prompt"] = prompt
        return response_model(
            blocks=[],
            skipped_tasks=[],
            plan_summary="Plan lightly.",
        )

    monkeypatch.setattr("app.domains.learnings.service.active_learnings_context", fake_context)
    monkeypatch.setattr(
        "app.ai.day_planner._get_recent_feedback",
        AsyncMock(
            return_value='[{"date":"2026-06-30","action":"rejected","reason":"Forgot dinner before grocery run again."}]'
        ),
    )
    planner = DayPlanner(SimpleNamespace(complete=fake_complete, model="test"))

    day_plan = DayPlan(
        date=date(2026, 7, 1),
        scheduled_blocks=[],
        gcal_events=[],
        unscheduled_tasks=[
            SimpleNamespace(
                id="task-1",
                title="Start project draft with a 30 minute block",
                estimated_minutes=30,
                priority=1,
                life_area="work",
                effort_category="deep_work",
                status="pending",
                goal_id=None,
                due_date=None,
                parent_goal_title=None,
                completed_at=None,
            )
        ],
        guidelines=[],
    )
    result = await planner.generate(db, sample_user.id, day_plan)

    assert result["error"] is False
    assert "Relevant learnings" in captured["prompt"]
    assert "Recent plan feedback" in captured["prompt"]
    assert "Don't put a high bar to start" in captured["prompt"]
    assert "Plan dinner before the grocery run" not in captured["prompt"]


@pytest.mark.asyncio
async def test_day_planner_prompt_uses_sleep_context_for_learning_relevance(
    monkeypatch, db, sample_user
):
    captured = {}

    async def fake_context(db, user_id, limit=None):
        return [
            {
                "id": "learn-sleep",
                "title": "Guard low-sleep days",
                "lesson": "After poor sleep, shorten the first focus block.",
                "trigger_pattern": "Low sleep quality and groggy mornings.",
                "reframe": "Reduce activation energy before demanding deep work.",
                "jarvis_reminder": "Start with a short block when sleep was rough.",
                "recent_evidence": [],
            },
            {
                "id": "learn-errand",
                "title": "Batch errands after lunch",
                "lesson": "Errands go better after the main work block.",
                "trigger_pattern": "Scattered midday errands.",
                "reframe": "Protect the morning first.",
                "jarvis_reminder": "Push errands later in the day.",
                "recent_evidence": [],
            },
        ]

    async def fake_complete(prompt, response_model, system_prompt=None, temperature=0.3):
        captured["prompt"] = prompt
        return response_model(
            blocks=[],
            skipped_tasks=[],
            plan_summary="Plan lightly.",
        )

    monkeypatch.setattr("app.domains.learnings.service.active_learnings_context", fake_context)
    monkeypatch.setattr(
        "app.ai.day_planner._get_recent_sleep",
        AsyncMock(return_value="Quality: 2/5, Notes: slept late and feel groggy"),
    )
    monkeypatch.setattr("app.ai.day_planner._get_recent_feedback", AsyncMock(return_value=None))
    planner = DayPlanner(SimpleNamespace(complete=fake_complete, model="test"))

    day_plan = DayPlan(
        date=date(2026, 7, 1),
        scheduled_blocks=[],
        gcal_events=[],
        unscheduled_tasks=[
            SimpleNamespace(
                id="task-1",
                title="Handle inbox cleanup",
                estimated_minutes=20,
                priority=2,
                life_area="work",
                effort_category="admin",
                status="pending",
                goal_id=None,
                due_date=None,
                parent_goal_title=None,
                completed_at=None,
            )
        ],
        guidelines=[],
    )

    result = await planner.generate(db, sample_user.id, day_plan)

    assert result["error"] is False
    assert "Relevant learnings" in captured["prompt"]
    assert "Guard low-sleep days" in captured["prompt"]
    assert "Batch errands after lunch" not in captured["prompt"]


@pytest.mark.asyncio
async def test_recent_feedback_serializes_utc_timestamps(db, sample_user):
    db.add(
        AiAuditLog(
            user_id=sample_user.id,
            source_id=None,
            action_type="day_plan_feedback",
            input_summary="planner",
            output_data={"action": "rejected", "reason": "Too aggressive"},
            user_decision=None,
            user_edits=None,
            model_used="test",
            created_at=datetime(2026, 7, 1, 6, 30, tzinfo=timezone.utc),
        )
    )
    await db.flush()

    feedback = await _get_recent_feedback(db, sample_user.id)

    assert feedback is not None
    assert '"created_at": "2026-07-01T06:30:00Z"' in feedback


@pytest.mark.asyncio
async def test_recent_feedback_normalizes_non_utc_offsets():
    log = SimpleNamespace(
        created_at=datetime(
            2026, 7, 1, 12, 0, tzinfo=timezone(timedelta(hours=5, minutes=30))
        ),
        output_data={"action": "accepted", "reason": "Good fit"},
    )
    db = AsyncMock()
    db.execute.return_value = SimpleNamespace(
        scalars=lambda: SimpleNamespace(all=lambda: [log])
    )

    feedback = await _get_recent_feedback(db, "user-1")

    assert feedback is not None
    assert '"created_at": "2026-07-01T06:30:00Z"' in feedback
