"""AI Day Planner service (Phase 11, D-10).

Assembles cross-domain context from compute_day output + sleep + feedback,
calls LLM for structured ProposedDayPlan, validates deterministically,
retries up to 2x on hard violations, and logs every attempt to ai_audit_logs.

Context assembly and generation are separate seams: `assemble_day_plan_context`
owns the five cross-domain reads, and `DayPlanner.generate` owns prompt
composition plus the retry loop. `DayPlanner.generate_from_db` is the combined
entry point both callers use.

Public API:
    assemble_day_plan_context(db, user_id, day_plan) -> DayPlanContext
    DayPlanner(llm).generate(context, planning_answer=None) -> PlanOutcome
    DayPlanner(llm).generate_from_db(db, user_id, day_plan) -> dict
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from inspect import isawaitable
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.llm import LLMClient
from app.ai.runner import LLMTask, Prompt
from app.ai.schemas import ProposedDayPlan
from app.core.time import to_local, user_tz
from app.domains.planner.schemas import (
    DayPlan,
    GuidelineProgressOut,
    TaskSummaryOut,
    TimeBlockOut,
)
from app.domains.planner.validator import (
    parse_work_duration_target,
    validate_proposed_plan,
    validate_work_duration_guidelines,
)

logger = logging.getLogger(__name__)


async def _get_journal_tomorrow_preferences(
    db: AsyncSession, user_id: str, target_date: date
) -> str:
    from app.core.models import InputSource
    from app.domains.suggestions.models import Suggestion

    rows = await db.execute(
        select(Suggestion)
        .join(InputSource, Suggestion.input_source_id == InputSource.id)
        .where(
            Suggestion.user_id == user_id,
            Suggestion.status == "approved",
            Suggestion.type.in_(("task_update", "tomorrow_candidate")),
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date == target_date - timedelta(days=1),
        )
    )
    items = []
    suggestions = rows.scalars()
    if isawaitable(suggestions):
        suggestions.close()
        return ""
    for suggestion in suggestions:
        parsed = suggestion.parsed_data or {}
        if parsed.get("prefer_tomorrow"):
            items.append({"task_id": parsed.get("target_task_id"), "reason": suggestion.body_text})
    return json.dumps(items) if items else ""


DAY_PLAN_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Plan the user's day by scheduling their pending tasks into time blocks.\n\n"
    "Scheduling heuristics:\n"
    "- Due-date tasks MUST be scheduled before their deadline\n"
    "- Priority 1-2 tasks get the best focus windows (morning for deep work)\n"
    "- Respect estimated_minutes for each task\n"
    "- GCal events are immovable constraints — never overlap them\n"
    "- Existing scheduled blocks are already accepted plans — never move or replace them\n"
    "- You may leave tasks unscheduled if the day is too full — include them "
    "in skipped_tasks with reasoning\n"
    "- Mix effort categories within the day — alternate deep work with lighter tasks\n"
    "- Include breaks between intense focus blocks (at least 15min every 90min)\n"
    "- Use relevant learnings as gentle context when they directly match the day's constraints; "
    "do not mention every learning.\n"
    "- Consider sleep quality and energy levels when placing demanding tasks\n\n"
    "Output JSON with this exact structure:\n"
    "{\n"
    '  "blocks": [\n'
    "    {\n"
    '      "starts_at": "HH:MM",\n'
    '      "ends_at": "HH:MM",\n'
    '      "block_type": "task"|"focus"|"break"|"personal"|"meeting",\n'
    '      "effort_category": "deep_work"|"errand"|"admin"|"creative"|"social"|"exercise"|null,\n'
    '      "life_area": "work"|"personal",\n'
    '      "task_ids": ["task-uuid-1"],\n'
    '      "reasoning": "Why this task at this time",\n'
    '      "is_existing_move": false\n'
    "    }\n"
    "  ],\n"
    '  "skipped_tasks": [\n'
    '    {"task_id": "uuid", "reasoning": "Why skipped"}\n'
    "  ],\n"
    '  "plan_summary": "One paragraph explaining the overall approach"\n'
    "}\n\n"
    "Rules:\n"
    "- Use 24-hour HH:MM format for all times\n"
    "- Every block MUST have a reasoning field explaining why that task at that time\n"
    "- task_ids references the actual task IDs from the pending tasks list\n"
    "- For task blocks, preserve the linked task life_area when available\n"
    "- For non-task blocks, choose life_area explicitly as work or personal\n"
    "- is_existing_move must always be false\n"
    "- Do NOT overlap blocks with each other or with GCal events\n"
    "- Keep all blocks within the available window\n"
)

MAX_ATTEMPTS = 3
_VALID_LIFE_AREAS = {"work", "personal"}
_LEARNING_CONTEXT_LIMIT = 8


@dataclass(frozen=True)
class _DayPlanPrompt:
    user: str


def _render_day_plan(payload: _DayPlanPrompt) -> Prompt:
    return Prompt(system=DAY_PLAN_SYSTEM, user=payload.user)


_DAY_PLAN = LLMTask(
    render=_render_day_plan,
    response_model=ProposedDayPlan,
    temperature=0.3,
)


@dataclass(frozen=True)
class DayPlanContext:
    """Everything one day-plan generation needs, assembled in one place.

    The raw `*_context` strings are the cross-domain reads that feed the prompt;
    `base_prompt` / `learning_match_context` are the precomputed prompt
    fragments, so generation does not rebuild the prompt or repeat the
    learning-relevance match.
    """

    db: AsyncSession
    user_id: str
    day_plan: DayPlan
    day_start: str
    day_end: str
    tz: ZoneInfo
    sleep_context: str | None
    feedback_context: str | None
    learnings_context: str | None
    journal_preferences: str
    base_prompt: str
    learning_match_context: str


@dataclass
class PlanOutcome:
    """The typed result of one generation run.

    `to_dict()` reproduces the three mutually exclusive wire shapes callers
    consume: a question, a validated proposal, or a validation failure.
    """

    error: bool = False
    proposal: dict | None = None
    question: dict | None = None
    attempts: int = 0
    violations: list[dict] = field(default_factory=list)
    soft_warnings: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        if self.error:
            return {"error": True, "violations": self.violations, "attempts": self.attempts}
        if self.question is not None:
            return {"error": False, "question": self.question, "attempts": self.attempts}
        return {
            "error": False,
            "proposal": self.proposal,
            "attempts": self.attempts,
            "soft_warnings": self.soft_warnings,
        }


async def assemble_day_plan_context(
    db: AsyncSession,
    user_id: str,
    day_plan: DayPlan,
    day_start: str = "08:00",
    day_end: str = "22:00",
) -> DayPlanContext:
    """Run the five cross-domain reads and package them for generation.

    Reads happen in the same order as the original prompt assembly: the user's
    timezone first (the prompt renders on their wall clock), then sleep,
    feedback, learnings (which match against the prompt + sleep text), and the
    journal's priorities for the day.
    """
    tz = await user_tz(db, user_id)
    base_prompt = _build_base_prompt(day_plan, day_start, day_end, tz)
    learning_match_context = base_prompt

    sleep_context = await _get_recent_sleep(db, user_id, day_plan.date)
    if sleep_context:
        learning_match_context += f"\n\nLast night's sleep:\n{sleep_context}"

    feedback_context = await _get_recent_feedback(db, user_id)
    learnings_context = await _get_active_learnings_context(db, user_id, learning_match_context)
    journal_preferences = await _get_journal_tomorrow_preferences(db, user_id, day_plan.date)

    return DayPlanContext(
        db=db,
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


def material_tradeoff_question(day_plan, preferences: list[dict]) -> dict | None:
    preferred_ids = {item.get("task_id") for item in preferences if item.get("task_id")}
    preferred = [task for task in day_plan.unscheduled_tasks if task.id in preferred_ids]
    preferred_minutes = sum(task.estimated_minutes or 30 for task in preferred)
    committed_minutes = sum(
        max(0, int((block.ends_at - block.starts_at).total_seconds() // 60))
        for block in day_plan.scheduled_blocks
        if block.ends_at is not None
    )
    if len(preferred) < 2 or preferred_minutes <= max(0, 14 * 60 - committed_minutes):
        return None
    names = ", ".join(task.title for task in preferred[:2])
    return {
        "id": "journal_priority_tradeoff",
        "prompt": f"Tomorrow cannot fit both journal priorities: {names}. Which should lead?",
        "choices": [
            {"id": preferred[0].id, "label": preferred[0].title},
            {"id": preferred[1].id, "label": preferred[1].title},
        ],
    }


_LEARNING_MATCH_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "before",
        "being",
        "count",
        "counts",
        "could",
        "every",
        "first",
        "from",
        "have",
        "into",
        "just",
        "more",
        "other",
        "should",
        "still",
        "suggest",
        "than",
        "that",
        "their",
        "them",
        "then",
        "there",
        "these",
        "this",
        "use",
        "useful",
        "very",
        "when",
        "with",
        "work",
        "your",
    }
)


def _clean_life_area(value: str | None) -> str | None:
    if value in _VALID_LIFE_AREAS:
        return value
    return None


def _collect_task_life_areas(day_plan: DayPlan) -> dict[str, str]:
    task_life_areas: dict[str, str] = {}
    for task in day_plan.unscheduled_tasks:
        life_area = _clean_life_area(getattr(task, "life_area", None))
        if life_area:
            task_life_areas[task.id] = life_area

    for block in day_plan.scheduled_blocks:
        for task in block.tasks or []:
            life_area = _clean_life_area(getattr(task, "life_area", None))
            if life_area:
                task_life_areas[task.id] = life_area

    return task_life_areas


def _life_area_from_task_ids(task_ids: list[str], task_life_areas: dict[str, str]) -> str | None:
    areas = {task_life_areas.get(task_id) for task_id in task_ids}
    areas.discard(None)
    if len(areas) == 1:
        return next(iter(areas))
    return None


def _apply_life_area_fallback(
    proposal: ProposedDayPlan, task_life_areas: dict[str, str]
) -> ProposedDayPlan:
    blocks = []
    for block in proposal.blocks:
        life_area = _clean_life_area(getattr(block, "life_area", None)) or "personal"
        if block.task_ids:
            derived = _life_area_from_task_ids(block.task_ids, task_life_areas)
            if derived:
                life_area = derived
        blocks.append(block.model_copy(update={"life_area": life_area}))
    return proposal.model_copy(update={"blocks": blocks})


def _weekday_work_guidelines(day_plan: DayPlan) -> list[GuidelineProgressOut]:
    if day_plan.date.weekday() >= 5:
        return []
    return [
        guideline
        for guideline in day_plan.guidelines
        if guideline.kind == "generic"
        and guideline.dow_applies_today
        and parse_work_duration_target(guideline.generic.text) is not None
    ]


def _prioritize_weekday_tasks(
    tasks: list[TaskSummaryOut], target_date: date
) -> list[TaskSummaryOut]:
    if target_date.weekday() >= 5:
        return tasks

    def priority(task: TaskSummaryOut) -> int:
        due_date = getattr(task, "due_date", None)
        if getattr(task, "life_area", "personal") == "personal" and (
            getattr(task, "priority", None) == 1 or (due_date and due_date <= target_date)
        ):
            return 0
        return 1 if getattr(task, "life_area", "personal") == "work" else 2

    return sorted(tasks, key=priority)


class DayPlanner:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def generate(
        self,
        context: DayPlanContext,
        *,
        planning_answer: str | None = None,
    ) -> PlanOutcome:
        """Generate a validated AI day plan proposal from assembled context.

        Returns a `PlanOutcome`; `to_dict()` reproduces the wire shapes:
          - error=False, question={...}, attempts=0 when a tradeoff is pending
          - error=False, proposal={...}, attempts=N, soft_warnings=[...] on success
          - error=True, violations=[...], attempts=N on failure after retries
        """
        day_plan = context.day_plan
        user_id = context.user_id
        day_start = context.day_start
        day_end = context.day_end

        # The assembled match context is the base prompt plus sleep; feedback,
        # learnings and journal priorities continue the same user message.
        user_msg = context.learning_match_context
        task_life_areas = _collect_task_life_areas(day_plan)
        work_duration_guidelines = _weekday_work_guidelines(day_plan)

        if context.feedback_context:
            user_msg += f"\n\nRecent plan feedback (last 7 days):\n{context.feedback_context}"

        if context.learnings_context:
            user_msg += f"\n\nRelevant learnings:\n{context.learnings_context}"

        if context.journal_preferences:
            user_msg += f"\n\nJournal priorities for today:\n{context.journal_preferences}"
            preferences = json.loads(context.journal_preferences)
            question = material_tradeoff_question(day_plan, preferences)
            if question and not planning_answer:
                return PlanOutcome(question=question, attempts=0)
            if planning_answer:
                user_msg += f"\n\nUser chose this priority for the tradeoff: {planning_answer}"

        # Retry loop (D-07: up to 2 retries = 3 total attempts)
        attempts = 0
        last_violations = []
        work_target_retry_used = False

        for attempt in range(MAX_ATTEMPTS):
            attempts = attempt + 1
            prompt = user_msg

            # On retry, append violation details for the LLM to fix
            if attempt > 0 and last_violations:
                violations_text = json.dumps([v.model_dump() for v in last_violations], indent=2)
                prompt += (
                    f"\n\nRetry — fix these violations from your previous attempt:\n"
                    f"{violations_text}\n"
                    "Adjust the blocks to resolve ALL violations listed above."
                )

            logger.info(
                "Day plan generation attempt=%d/%d user=%s tasks=%d gcal=%d",
                attempts,
                MAX_ATTEMPTS,
                user_id,
                len(day_plan.unscheduled_tasks),
                len(day_plan.gcal_events),
            )

            try:
                result = await _DAY_PLAN.run(self.llm, _DayPlanPrompt(user=prompt))
                result = _apply_life_area_fallback(result, task_life_areas)
            except Exception:
                logger.exception("Day plan LLM call failed attempt=%d user=%s", attempts, user_id)
                continue

            # Validate the proposal
            validation = validate_proposed_plan(
                proposed=result,
                gcal_events=day_plan.gcal_events,
                day_start_time=day_start,
                day_end_time=day_end,
            )

            active_generic = [
                g for g in day_plan.guidelines if g.kind == "generic" and g.dow_applies_today
            ]
            generic_to_audit = [g for g in active_generic if g not in work_duration_guidelines]
            if generic_to_audit:
                from app.ai.guideline_evaluator import validate_generic_plan
                from app.domains.planner.validator import HardViolation, SoftWarning

                generic_violations = await validate_generic_plan(
                    self.llm, result.blocks, generic_to_audit
                )

                for v in generic_violations:
                    target_g = None
                    for g in active_generic:
                        if str(g.guideline_id) == str(v.gcal_event_id):
                            target_g = g
                            break

                    import contextlib

                    block_idx = 0
                    if v.time_block_id:
                        with contextlib.suppress(ValueError):
                            block_idx = int(v.time_block_id)

                    if target_g and target_g.is_hard:
                        validation.hard_violations.append(
                            HardViolation(
                                block_index=block_idx, constraint="hard_guideline", detail=v.reason
                            )
                        )
                    else:
                        g_id = target_g.guideline_id if target_g else (v.gcal_event_id or "")
                        validation.soft_warnings.append(
                            SoftWarning(block_index=block_idx, guideline_id=g_id, detail=v.reason)
                        )

                validation.is_valid = len(validation.hard_violations) == 0

            work_warnings = validate_work_duration_guidelines(result, work_duration_guidelines)

            if validation.is_valid and work_warnings and not work_target_retry_used:
                work_target_retry_used = True
                last_violations = work_warnings
                continue

            if validation.is_valid:
                validation.soft_warnings.extend(work_warnings)
                # Log success (AIPLAN-08)
                await log_llm_call(
                    db=context.db,
                    user_id=context.user_id,
                    action_type="day_plan_generate",
                    input_summary=(
                        f"Tasks: {len(day_plan.unscheduled_tasks)} "
                        f"GCal: {len(day_plan.gcal_events)}"
                    ),
                    output_data={
                        "plan_summary": result.plan_summary,
                        "block_count": len(result.blocks),
                        "skipped_count": len(result.skipped_tasks),
                        "attempts": attempts,
                        "soft_warnings": [w.model_dump() for w in validation.soft_warnings],
                    },
                    model_used=self.llm.model,
                )
                logger.info(
                    "Day plan generated successfully attempt=%d blocks=%d skipped=%d",
                    attempts,
                    len(result.blocks),
                    len(result.skipped_tasks),
                )
                return PlanOutcome(
                    proposal=result.model_dump(),
                    attempts=attempts,
                    soft_warnings=[w.model_dump() for w in validation.soft_warnings],
                )

            # Validation failed — prepare for retry
            last_violations = validation.hard_violations
            logger.warning(
                "Day plan validation failed attempt=%d violations=%d user=%s",
                attempts,
                len(validation.hard_violations),
                user_id,
            )

        # All attempts exhausted — log failure and return error
        await log_llm_call(
            db=context.db,
            user_id=context.user_id,
            action_type="day_plan_generate",
            input_summary=(
                f"FAILED after {attempts} attempts. "
                f"Tasks: {len(day_plan.unscheduled_tasks)} "
                f"GCal: {len(day_plan.gcal_events)}"
            ),
            output_data={
                "error": True,
                "violations": [v.model_dump() for v in last_violations],
                "attempts": attempts,
            },
            model_used=self.llm.model,
        )
        logger.error(
            "Day plan generation failed after %d attempts user=%s violations=%d",
            attempts,
            user_id,
            len(last_violations),
        )
        return PlanOutcome(
            error=True,
            violations=[v.model_dump() for v in last_violations],
            attempts=attempts,
        )

    async def generate_from_db(
        self,
        db: AsyncSession,
        user_id: str,
        day_plan: DayPlan,
        day_start: str = "08:00",
        day_end: str = "22:00",
        planning_answer: str | None = None,
    ) -> dict:
        """Assemble the context, generate, and return the callers' wire dict."""
        context = await assemble_day_plan_context(db, user_id, day_plan, day_start, day_end)
        outcome = await self.generate(context, planning_answer=planning_answer)
        return outcome.to_dict()


def _build_base_prompt(
    day_plan: DayPlan,
    day_start: str,
    day_end: str,
    tz: ZoneInfo | None = None,
) -> str:
    """Assemble the base user prompt from day_plan components (D-10)."""
    sections: list[str] = []

    # Section 1: Date and window
    sections.append(
        f"Today's date: {day_plan.date.isoformat()}\nAvailable window: {day_start} - {day_end}"
    )

    # Section 2: Calendar events (immovable)
    if day_plan.gcal_events:
        gcal_text = _format_gcal_events(day_plan.gcal_events)
        sections.append(f"Calendar events (immovable):\n{gcal_text}")

    # Section 3: Currently scheduled blocks (D-13: moveable context)
    if day_plan.scheduled_blocks:
        blocks_text = _format_scheduled_blocks(day_plan.scheduled_blocks, tz or ZoneInfo("UTC"))
        sections.append(
            "Currently scheduled blocks "
            "(you may suggest keeping, moving, or replacing):\n"
            f"{blocks_text}"
        )

    # Section 4: Pending tasks to schedule. A board handoff carries the user's
    # own sequence, which the planner must keep rather than re-sorting.
    if day_plan.unscheduled_tasks:
        if getattr(day_plan, "preferred_task_order", None):
            tasks = day_plan.unscheduled_tasks
            tasks_text = _format_tasks(tasks)
            sections.append(
                "Pending tasks to schedule (the user's intended order — keep this "
                f"sequence unless a constraint forces otherwise):\n{tasks_text}"
            )
        else:
            tasks = _prioritize_weekday_tasks(day_plan.unscheduled_tasks, day_plan.date)
            tasks_text = _format_tasks(tasks)
            sections.append(f"Pending tasks to schedule:\n{tasks_text}")

    # Section 5: Guidelines (with weekly pace per D-11)
    if day_plan.guidelines:
        guidelines_text = _format_guidelines(day_plan.guidelines)
        sections.append(f"Guidelines:\n{guidelines_text}")

    work_guidelines = _weekday_work_guidelines(day_plan)
    if work_guidelines:
        targets = ", ".join(g.generic.text for g in work_guidelines)
        sections.append(
            "Weekday work priority:\n"
            f"- First reserve enough work blocks to meet: {targets}\n"
            "- Then schedule remaining work before ordinary personal tasks\n"
            "- Personal priority-1 and due/overdue tasks may take precedence"
        )

    return "\n\n".join(sections)


# --- Helper formatting functions ---


def _format_gcal_events(events: list[dict]) -> str:
    """Format GCal events as JSON list for the LLM prompt."""
    formatted = []
    for event in events:
        entry = {
            "summary": event.get("summary", "Untitled"),
            "start_time": event.get("start_dt") or event.get("start", ""),
            "end_time": event.get("end_dt") or event.get("end", ""),
            "all_day": event.get("all_day", False) or event.get("is_all_day", False),
        }
        formatted.append(entry)
    return json.dumps(formatted, indent=2, default=str)


def _format_tasks(tasks: list[TaskSummaryOut]) -> str:
    """Format pending tasks as JSON list for the LLM prompt."""
    formatted = []
    for task in tasks:
        entry = {
            "id": task.id,
            "title": task.title,
            "priority": task.priority,
            "estimated_minutes": task.estimated_minutes,
            "effort_category": task.effort_category,
            "due_date": task.due_date.isoformat() if task.due_date else None,
            "goal_id": task.goal_id,
        }
        life_area = _clean_life_area(getattr(task, "life_area", None))
        if life_area:
            entry["life_area"] = life_area
        formatted.append(entry)
    return json.dumps(formatted, indent=2)


def _format_guidelines(guidelines: list[GuidelineProgressOut]) -> str:
    """Format active generic guidelines for the planner prompt."""
    lines: list[str] = []
    for g in guidelines:
        if g.kind == "generic":
            lines.append(f"- [{'HARD' if g.is_hard else 'soft'}] {g.generic.text}")
    return "\n".join(lines) if lines else "No active guidelines."


def _format_scheduled_blocks(blocks: list[TimeBlockOut], tz: ZoneInfo) -> str:
    """Format existing scheduled blocks as JSON (D-13: AI can suggest moving).

    Times are rendered on the user's wall clock, not the stored UTC instant, so
    the model is not asked to plan around a 19:00 that is really 00:30 local (#201).
    """
    formatted = []
    for block in blocks:
        task_titles = [t.title for t in block.tasks] if block.tasks else []
        entry = {
            "id": block.id,
            "starts_at": to_local(block.starts_at, tz).strftime("%H:%M") if block.starts_at else "",
            "ends_at": to_local(block.ends_at, tz).strftime("%H:%M") if block.ends_at else "",
            "block_type": block.block_type,
            "effort_category": block.effort_category,
            "tasks": task_titles,
        }
        life_area = _clean_life_area(getattr(block, "life_area", None))
        if life_area:
            entry["life_area"] = life_area
        formatted.append(entry)
    return json.dumps(formatted, indent=2)


async def _get_recent_sleep(db: AsyncSession, user_id: str, target_date: date) -> str | None:
    """Query most recent sleep log for context (D-10 conditional section)."""
    from app.domains.sleep.models import SleepLog

    result = await db.execute(
        select(SleepLog)
        .where(SleepLog.user_id == user_id, SleepLog.date <= target_date)
        .order_by(SleepLog.date.desc())
        .limit(1)
    )
    log = result.scalar_one_or_none()
    if log is None:
        return None

    parts: list[str] = []
    if log.bed_time:
        parts.append(f"Bed time: {log.bed_time.strftime('%H:%M')}")
    if log.wake_time:
        parts.append(f"Wake time: {log.wake_time.strftime('%H:%M')}")
    if log.quality_score is not None:
        parts.append(f"Quality: {log.quality_score}/5")
    if log.notes:
        parts.append(f"Notes: {log.notes}")

    return ", ".join(parts) if parts else None


async def _get_recent_feedback(db: AsyncSession, user_id: str, days: int = 7) -> str | None:
    """Query ai_audit_logs for recent day_plan_feedback (D-12)."""
    from app.domains.audit.models import AiAuditLog

    cutoff = datetime.now(UTC) - timedelta(days=days)
    result = await db.execute(
        select(AiAuditLog)
        .where(
            AiAuditLog.user_id == user_id,
            AiAuditLog.action_type == "day_plan_feedback",
        )
        .order_by(AiAuditLog.created_at.desc())
        .limit(10)
    )
    logs = list(result.scalars().all())
    if not logs:
        return None

    feedback_entries = []
    for log in logs:
        created_at = log.created_at
        if created_at:
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=UTC)
            else:
                created_at = created_at.astimezone(UTC)
            if created_at.date() < cutoff.date():
                continue
        entry = {
            "created_at": created_at.isoformat().replace("+00:00", "Z") if created_at else "",
            "action": log.output_data.get("action", "unknown") if log.output_data else "unknown",
            "reason": log.output_data.get("reason", "") if log.output_data else "",
        }
        feedback_entries.append(entry)

    return json.dumps(feedback_entries, indent=2)


async def _get_active_learnings_context(
    db: AsyncSession, user_id: str, context_text: str
) -> str | None:
    from app.domains.learnings.service import active_learnings_context

    learnings = await active_learnings_context(db, user_id)
    if not learnings:
        return None
    return _serialize_relevant_learnings(learnings, context_text)


def _serialize_relevant_learnings(learnings: list[dict], context_text: str) -> str | None:
    context_tokens = _tokenize_learning_text(context_text)
    if not context_tokens:
        return None

    formatted = []
    for item in learnings:
        learning_tokens = _tokenize_learning_text(
            " ".join(
                str(value)
                for value in (
                    item.get("title"),
                    item.get("lesson"),
                    item.get("trigger_pattern"),
                    item.get("reframe"),
                    item.get("jarvis_reminder"),
                    " ".join(
                        str(evidence.get("summary", ""))
                        for evidence in item.get("recent_evidence", [])
                    ),
                )
                if value
            )
        )
        if not (context_tokens & learning_tokens):
            continue
        formatted.append(
            {
                "title": item["title"],
                "lesson": item["lesson"],
                "trigger_pattern": item.get("trigger_pattern"),
                "reframe": item.get("reframe"),
                "jarvis_reminder": item.get("jarvis_reminder"),
                "recent_evidence": item.get("recent_evidence", []),
            }
        )
        if len(formatted) >= _LEARNING_CONTEXT_LIMIT:
            break

    if not formatted:
        return None
    return json.dumps(formatted, indent=2)


def _tokenize_learning_text(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) >= 3 and token not in _LEARNING_MATCH_STOPWORDS
    }
