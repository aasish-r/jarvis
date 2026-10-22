"""Unit tests for the day planner validator (Phase 11, Plan 01).

Tests cover all four hard constraints from D-06:
  (a) GCal overlap rejection
  (b) Block mutual overlap rejection (except parallel tasks)
  (c) Day boundary violations
"""

from datetime import UTC, date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from app.ai.day_planner import (
    DayPlanContext,
    DayPlanner,
    PlanOutcome,
    _build_base_prompt,
    _get_recent_feedback,
    assemble_day_plan_context,
    material_tradeoff_question,
)
from app.ai.schemas import ProposedBlock, ProposedDayPlan, SkippedTask
from app.domains.audit.models import AiAuditLog
from app.domains.planner.schemas import DayPlan
from app.domains.planner.validator import (
    parse_work_duration_target,
    validate_proposed_plan,
    validate_work_duration_guidelines,
)


@pytest.fixture
async def auth_headers(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "planner-focus@example.com", "password": "p", "name": "Planner"},
    )
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.mark.asyncio
async def test_day_plan_exposes_only_compact_focus_wellbeing(client, auth_headers):
    response = await client.get("/api/planner/day?date=2026-07-01", headers=auth_headers)

    assert response.status_code == 200
    wellbeing = response.json()["digital_wellbeing"]
    assert {"segments", "focus_block_compliance", "focus_summary"} <= wellbeing.keys()
    assert "totals" not in wellbeing
    assert "top_distractions" not in wellbeing


def _make_plan(
    blocks: list[ProposedBlock], skipped: list[SkippedTask] | None = None
) -> ProposedDayPlan:
    return ProposedDayPlan(
        blocks=blocks,
        skipped_tasks=skipped or [],
        plan_summary="Test plan",
    )


def test_material_tradeoff_question_only_when_priorities_do_not_fit():
    day_plan = SimpleNamespace(
        unscheduled_tasks=[
            SimpleNamespace(id="a", title="Proposal", estimated_minutes=480),
            SimpleNamespace(id="b", title="Interview prep", estimated_minutes=480),
        ],
        scheduled_blocks=[
            SimpleNamespace(starts_at=datetime(2026, 7, 1, 8), ends_at=datetime(2026, 7, 1, 20))
        ],
    )

    question = material_tradeoff_question(day_plan, [{"task_id": "a"}, {"task_id": "b"}])

    assert question["id"] == "journal_priority_tradeoff"
    assert len(question["choices"]) == 2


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


class _ScriptedPlannerLLM:
    """A scripted `LLMClient` fake that returns pre-built proposals (ADR-0010)."""

    model = "scripted-planner"

    def __init__(self, *responses: ProposedDayPlan):
        self._responses = list(responses)
        self.calls = 0
        self.prompts: list[str] = []

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        self.prompts.append(prompt)
        response = self._responses[min(self.calls, len(self._responses) - 1)]
        self.calls += 1
        return response


class _AuditDb:
    """The slice of `AsyncSession` that `log_llm_call` touches."""

    def __init__(self):
        self.added: list[AiAuditLog] = []
        self.flush_count = 0

    def add(self, value: AiAuditLog) -> None:
        self.added.append(value)

    async def flush(self) -> None:
        self.flush_count += 1


def _day_plan_context(
    day_plan,
    *,
    sleep_context: str | None = None,
    feedback_context: str | None = None,
    learnings_context: str | None = None,
    journal_preferences: str = "",
    db: _AuditDb | None = None,
    user_id: str = "u-1",
    day_start: str = "08:00",
    day_end: str = "22:00",
    tz: ZoneInfo = ZoneInfo("UTC"),
) -> DayPlanContext:
    """A literal context, as `assemble_day_plan_context` would build it."""
    base_prompt = _build_base_prompt(day_plan, day_start, day_end, tz)
    learning_match_context = base_prompt
    if sleep_context:
        learning_match_context += f"\n\nLast night's sleep:\n{sleep_context}"
    return DayPlanContext(
        db=db if db is not None else _AuditDb(),
        user_id=user_id,
        day_plan=day_plan,
        day_start=day_start,
        day_end=day_end,
        tz=tz,
        sleep_context=sleep_context,
        feedback_context=feedback_context,
        learnings_context=learnings_context,
        journal_preferences=journal_preferences,
        base_prompt=base_prompt,
        learning_match_context=learning_match_context,
    )


@pytest.fixture(autouse=True)
def _local_clock(monkeypatch):
    """The planner prompt renders on the user's wall clock (#201).

    These unit tests mock the database, so resolve the zone directly instead of
    letting ``user_tz`` issue a query.
    """

    async def _tz(db, user_id):
        return ZoneInfo("UTC")

    monkeypatch.setattr("app.ai.day_planner.user_tz", _tz)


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
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is True
        assert result.hard_violations == []
        assert result.soft_warnings == []


class TestWorkDurationGuidelines:
    def test_parses_hours_from_work_guideline(self):
        assert parse_work_duration_target("Focus for 4 hours on work") == 240

    def test_warns_when_proposal_is_short_of_parsed_work_target(self):
        plan = _make_plan(
            blocks=[
                ProposedBlock(
                    starts_at="09:00",
                    ends_at="10:30",
                    block_type="focus",
                    life_area="work",
                    task_ids=[],
                    reasoning="Work first",
                )
            ]
        )
        guidelines = [
            SimpleNamespace(
                guideline_id="work-hours",
                generic=SimpleNamespace(text="Focus for 2 hours on work"),
            )
        ]

        warnings = validate_work_duration_guidelines(plan, guidelines)

        assert len(warnings) == 1
        assert warnings[0].guideline_id == "work-hours"
        assert (
            warnings[0].detail
            == "90 minutes of work planned; 30 minutes short of the 2-hour target."
        )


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
            day_start_time="08:00",
            day_end_time="22:00",
        )
        assert result.is_valid is False
        assert any(v.constraint == "day_boundary" for v in result.hard_violations)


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
        llm = _ScriptedPlannerLLM(proposed)
        context = _day_plan_context(day_plan)

        outcome = await DayPlanner(llm).generate(context)

        assert outcome.error is False
        assert outcome.proposal["blocks"][0]["life_area"] == "work"
        # The success audit row still records the action and attempt count.
        assert context.db.added[0].action_type == "day_plan_generate"
        assert context.db.added[0].output_data["attempts"] == 1

    async def test_generate_retries_a_short_work_target_then_returns_a_soft_warning(self):
        day_plan = SimpleNamespace(
            date=date(2026, 8, 3),
            scheduled_blocks=[],
            gcal_events=[],
            unscheduled_tasks=[],
            guidelines=[
                SimpleNamespace(
                    kind="generic",
                    guideline_id="work-hours",
                    is_hard=False,
                    dow_applies_today=True,
                    generic=SimpleNamespace(text="Focus for 2 hours on work"),
                )
            ],
        )
        proposed = ProposedDayPlan(
            blocks=[
                ProposedBlock(
                    starts_at="09:00",
                    ends_at="10:00",
                    block_type="focus",
                    life_area="work",
                    task_ids=[],
                    reasoning="Work first",
                )
            ],
            skipped_tasks=[],
            plan_summary="One hour available.",
        )
        llm = _ScriptedPlannerLLM(proposed)
        context = _day_plan_context(day_plan)

        outcome = await DayPlanner(llm).generate(context)

        assert outcome.error is False
        assert llm.calls == 2
        assert outcome.soft_warnings[0]["guideline_id"] == "work-hours"
        assert context.db.added[0].output_data["attempts"] == 2
        assert context.db.added[0].output_data["soft_warnings"] == outcome.soft_warnings

    def test_weekday_prompt_lists_work_before_ordinary_personal_tasks(self):
        def task(task_id, life_area, priority, due_date=None):
            return SimpleNamespace(
                id=task_id,
                title=task_id,
                life_area=life_area,
                priority=priority,
                due_date=due_date,
                estimated_minutes=30,
                effort_category="admin",
                goal_id=None,
            )

        day_plan = SimpleNamespace(
            date=date(2026, 8, 3),
            scheduled_blocks=[],
            gcal_events=[],
            guidelines=[],
            unscheduled_tasks=[
                task("personal-later", "personal", 3),
                task("work", "work", 3),
                task("personal-urgent", "personal", 1),
            ],
        )

        prompt = _build_base_prompt(day_plan, "08:00", "22:00")

        assert prompt.index("personal-urgent") < prompt.index('"id": "work"')
        assert prompt.index('"id": "work"') < prompt.index("personal-later")


class TestDayPlannerTradeoffQuestion:
    async def test_generate_returns_the_tradeoff_question_without_calling_the_model(self):
        day_plan = SimpleNamespace(
            date=date(2026, 8, 3),
            scheduled_blocks=[],
            gcal_events=[],
            unscheduled_tasks=[
                SimpleNamespace(
                    id="a",
                    title="Proposal",
                    priority=1,
                    estimated_minutes=480,
                    effort_category="deep_work",
                    due_date=None,
                    goal_id=None,
                ),
                SimpleNamespace(
                    id="b",
                    title="Interview prep",
                    priority=1,
                    estimated_minutes=480,
                    effort_category="deep_work",
                    due_date=None,
                    goal_id=None,
                ),
            ],
            guidelines=[],
        )
        llm = _ScriptedPlannerLLM()
        context = _day_plan_context(
            day_plan, journal_preferences='[{"task_id": "a"}, {"task_id": "b"}]'
        )

        outcome = await DayPlanner(llm).generate(context)

        assert outcome.error is False
        assert outcome.question["id"] == "journal_priority_tradeoff"
        assert outcome.to_dict() == {"error": False, "question": outcome.question, "attempts": 0}
        assert llm.calls == 0
        assert context.db.added == []


class TestPlanOutcome:
    def test_question_shape_carries_only_the_question(self):
        question = {"id": "journal_priority_tradeoff", "prompt": "Which leads?", "choices": []}

        wire = PlanOutcome(question=question).to_dict()

        assert wire == {"error": False, "question": question, "attempts": 0}
        assert list(wire) == ["error", "question", "attempts"]

    def test_proposal_shape_carries_soft_warnings(self):
        proposal = {"blocks": [], "skipped_tasks": [], "plan_summary": "A light day."}
        warnings = [{"block_index": 0, "guideline_id": "work-hours", "detail": "short"}]

        wire = PlanOutcome(proposal=proposal, attempts=2, soft_warnings=warnings).to_dict()

        assert wire == {
            "error": False,
            "proposal": proposal,
            "attempts": 2,
            "soft_warnings": warnings,
        }
        assert list(wire) == ["error", "proposal", "attempts", "soft_warnings"]

    def test_failure_shape_carries_violations(self):
        violations = [{"block_index": 0, "constraint": "day_boundary", "detail": "outside"}]

        wire = PlanOutcome(error=True, violations=violations, attempts=3).to_dict()

        assert wire == {"error": True, "violations": violations, "attempts": 3}
        assert list(wire) == ["error", "violations", "attempts"]


class TestDayPlanContextAssembly:
    async def test_assemble_day_plan_context_carries_every_cross_domain_read(self, monkeypatch):
        day_plan = SimpleNamespace(
            date=date(2026, 8, 3),
            scheduled_blocks=[],
            gcal_events=[],
            unscheduled_tasks=[],
            guidelines=[],
        )
        db = AsyncMock()
        tz = ZoneInfo("Asia/Kolkata")
        sleep = "Quality: 2/5, Notes: rough night"
        feedback = '[{"action": "accepted"}]'
        learnings = '[{"title": "Guard low-sleep days"}]'
        journal = '[{"task_id": "task-1", "reason": "Annual review"}]'

        monkeypatch.setattr("app.ai.day_planner.user_tz", AsyncMock(return_value=tz))
        monkeypatch.setattr("app.ai.day_planner._get_recent_sleep", AsyncMock(return_value=sleep))
        monkeypatch.setattr(
            "app.ai.day_planner._get_recent_feedback", AsyncMock(return_value=feedback)
        )
        learnings_reader = AsyncMock(return_value=learnings)
        monkeypatch.setattr("app.ai.day_planner._get_active_learnings_context", learnings_reader)
        journal_reader = AsyncMock(return_value=journal)
        monkeypatch.setattr("app.ai.day_planner._get_journal_tomorrow_preferences", journal_reader)

        context = await assemble_day_plan_context(db, "user-1", day_plan)

        assert context.db is db
        assert context.user_id == "user-1"
        assert context.day_plan is day_plan
        assert context.day_start == "08:00"
        assert context.day_end == "22:00"
        assert context.tz == tz
        assert context.sleep_context == sleep
        assert context.feedback_context == feedback
        assert context.learnings_context == learnings
        assert context.journal_preferences == journal
        assert context.base_prompt.startswith("Today's date: 2026-08-03")
        assert sleep not in context.base_prompt
        assert (
            context.learning_match_context
            == f"{context.base_prompt}\n\nLast night's sleep:\n{sleep}"
        )
        # Learnings match against the base prompt + sleep, not feedback.
        assert sleep in learnings_reader.await_args.args[2]
        assert feedback not in learnings_reader.await_args.args[2]
        assert journal_reader.await_args.args[2] == day_plan.date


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
        digital_wellbeing={
            "segments": [],
            "focus_block_compliance": [],
            "focus_summary": {
                "required_focus_minutes": None,
                "today_focus_minutes": 0,
                "in_block_distraction_minutes": 0,
                "blocks": [],
            },
        },
    )
    result = await planner.generate_from_db(db, sample_user.id, day_plan)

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
        digital_wellbeing={
            "segments": [],
            "focus_block_compliance": [],
            "focus_summary": {
                "required_focus_minutes": None,
                "today_focus_minutes": 0,
                "in_block_distraction_minutes": 0,
                "blocks": [],
            },
        },
    )

    result = await planner.generate_from_db(db, sample_user.id, day_plan)

    assert result["error"] is False
    assert "Relevant learnings" in captured["prompt"]
    assert "Guard low-sleep days" in captured["prompt"]
    assert "Batch errands after lunch" not in captured["prompt"]


@pytest.mark.asyncio
async def test_recent_feedback_serializes_utc_timestamps(db, sample_user):
    created_at = datetime.now(UTC) - timedelta(days=1)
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
            created_at=created_at,
        )
    )
    await db.flush()

    feedback = await _get_recent_feedback(db, sample_user.id)

    assert feedback is not None
    assert f'"created_at": "{created_at.isoformat().replace("+00:00", "Z")}"' in feedback


@pytest.mark.asyncio
async def test_recent_feedback_normalizes_non_utc_offsets():
    created_at_utc = datetime.now(UTC) - timedelta(days=1)
    log = SimpleNamespace(
        created_at=created_at_utc.astimezone(timezone(timedelta(hours=5, minutes=30))),
        output_data={"action": "accepted", "reason": "Good fit"},
    )
    db = AsyncMock()
    db.execute.return_value = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [log]))

    feedback = await _get_recent_feedback(db, "user-1")

    assert feedback is not None
    assert f'"created_at": "{created_at_utc.isoformat().replace("+00:00", "Z")}"' in feedback
