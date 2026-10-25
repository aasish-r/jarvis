"""Turn a typed sentence into the shared Task Filter (ADR-0024).

The Assistant never routes ``tasks.list`` through this: it already fills the
filter as tool arguments. This parser exists for the web filter bar, and mirrors
the ``TaskParser`` prompt-wrapper pattern: an ``LLMTask`` renders the sentence
and the user's owned goals to a prompt, the model returns a loose proposal, and a
deterministic post-pass resolves goal names to owned ids, drops hallucinated
ids, and anchors relative dates to the user's local clock (``app.core.time``).
"""

import json
import logging
import re
from dataclasses import dataclass
from datetime import date, timedelta

from pydantic import BaseModel

from app.ai.llm import LLMClient
from app.ai.runner import LLMTask, Prompt
from app.core.time import week_span
from app.domains.tasks.schemas import TaskFilter

logger = logging.getLogger(__name__)

TASK_FILTER_PARSE_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Turn the user's sentence into structured task-filter JSON.\n\n"
    "Return JSON with only the fields you can infer (omit the rest):\n"
    "- query: free text to match against a task's title or description\n"
    "- status: 'open' (everything not done) or a task status\n"
    "- priority: 1-5 (1=urgent, 5=someday)\n"
    "- life_area: 'work' or 'personal'\n"
    "- goal_name: the name of a goal the sentence refers to\n"
    "- goal_id: a goal id only when you are certain it is one of the user's goals\n"
    "- due_after: lower bound on the due date, 'YYYY-MM-DD' or a relative phrase\n"
    "- due_before: upper bound on the due date, 'YYYY-MM-DD' or a relative phrase\n"
    "- scheduled_after: lower bound on the scheduled date, 'YYYY-MM-DD' or a relative phrase\n"
    "- scheduled_before: upper bound on the scheduled date, 'YYYY-MM-DD' or a relative phrase\n"
    "- unscheduled: true to match tasks with no scheduled date\n"
    "- recurring: true to match repeating tasks, false to match one-off tasks\n\n"
    "Use scheduled_after/scheduled_before when the sentence refers to when a task "
    "is scheduled; use due_after/due_before when it refers to a due date. "
    "Never invent goal ids. Today's date and the user's active goals are provided; "
    "use them for relative dates. If nothing can be interpreted, return {}."
)


class TaskFilterDraft(BaseModel):
    """The model's loose filter: goal and date values are resolved by the post-pass."""

    query: str | None = None
    status: str | None = None
    priority: int | None = None
    life_area: str | None = None
    goal_id: str | None = None
    goal_name: str | None = None
    due_after: str | None = None
    due_before: str | None = None
    scheduled_after: str | None = None
    scheduled_before: str | None = None
    unscheduled: bool | None = None
    recurring: bool | None = None


@dataclass(frozen=True)
class _FilterParseInput:
    text: str
    goals: list[dict] | None
    today: date | None


def _render_filter_parse(payload: _FilterParseInput) -> Prompt:
    goals_block = json.dumps(payload.goals, indent=2) if payload.goals else "No active goals."
    today_str = payload.today.isoformat() if payload.today else "not specified"
    user_msg = (
        f"Today's date: {today_str}\nUser's active goals:\n{goals_block}\n\n"
        f"Sentence: {payload.text}"
    )
    return Prompt(system=TASK_FILTER_PARSE_SYSTEM, user=user_msg)


_WEEKDAYS = {
    name: index
    for index, name in enumerate(
        ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    )
}
_MONTHS = {
    name: index
    for index, name in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        start=1,
    )
}
_RELATIVE_RE = re.compile(r"in (\d+) (day|days|week|weeks|month|months)$")

# Week phrases are whole windows, not points: "due this week" means the current
# Monday-to-Monday week, so both bounds are set from the shared week anchor.
_WEEK_PHRASES = {"last week": -1, "this week": 0, "next week": 1}


def _month_start(name: str, today: date) -> date | None:
    match = re.match(r"([a-z]+)(?:\s+(\d{4}))?$", name)
    if not match or match.group(1) not in _MONTHS:
        return None
    month = _MONTHS[match.group(1)]
    year = int(match.group(2)) if match.group(2) else today.year
    if match.group(2) is None and month < today.month:
        year += 1
    return date(year, month, 1)


def _resolve_date(value: str | None, today: date | None) -> date | None:
    """Resolve an ISO date or a relative phrase against the user-local ``today``."""
    if not value:
        return None
    text = value.strip().lower()
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    if today is None:
        return None
    if text in ("today", "now"):
        return today
    if text in ("tomorrow", "tmrw", "tmr"):
        return today + timedelta(days=1)
    if text == "yesterday":
        return today - timedelta(days=1)
    if text == "in a week":
        return today + timedelta(days=7)
    if text in ("next month", "in a month", "end of month"):
        return today + timedelta(days=30)
    relative = _RELATIVE_RE.match(text)
    if relative:
        amount = int(relative.group(1))
        unit = relative.group(2)
        days = (
            amount
            if unit.startswith("day")
            else 7 * amount
            if unit.startswith("week")
            else 30 * amount
        )
        return today + timedelta(days=days)
    if text in _WEEKDAYS:
        delta = (_WEEKDAYS[text] - today.weekday()) % 7 or 7
        return today + timedelta(days=delta)
    return _month_start(text, today)


def _resolve_week_window(
    after_value: str | None, before_value: str | None, today: date | None
) -> tuple[date, date] | None:
    """Expand a week phrase in either bound to the whole local week window.

    A bare "this week"/"next week" resolves to a bounded ``(start, end)`` on the
    shared Monday anchor (``app.core.time.week_span``), so "due this week" does
    not leak into all future tasks.
    """
    if today is None:
        return None
    for value in (after_value, before_value):
        offset = _WEEK_PHRASES.get((value or "").strip().lower())
        if offset is not None:
            monday, _ = week_span(today)
            start = monday + timedelta(days=7 * offset)
            return start, start + timedelta(days=7)
    return None


def _resolve_window(
    after_value: str | None, before_value: str | None, today: date | None
) -> tuple[date | None, date | None]:
    """Resolve one half-open ``[after, before)`` window against the local clock.

    A week phrase expands to its whole week. A lower and upper bound that land on
    the same day describe a *point* ("today"), not an empty window: the upper
    bound moves to the next day so ``[D, D+1)`` covers the whole day. A lone bound
    stays a bound.
    """
    week_window = _resolve_week_window(after_value, before_value, today)
    if week_window is not None:
        return week_window
    after = _resolve_date(after_value, today)
    before = _resolve_date(before_value, today)
    if after and before:
        if before < after:
            before = None
        elif before == after:
            before = before + timedelta(days=1)
    return after, before


def _resolve_goal(
    goals: list[dict] | None, goal_id: str | None, goal_name: str | None
) -> str | None:
    owned = goals or []
    if goal_id and any(goal.get("id") == goal_id for goal in owned):
        return goal_id
    wanted = (goal_name or "").strip().lower()
    if not wanted:
        return None
    for goal in owned:
        if (goal.get("name") or "").strip().lower() == wanted:
            return goal.get("id")
    for goal in owned:
        name = (goal.get("name") or "").strip().lower()
        if name and (name in wanted or wanted in name):
            return goal.get("id")
    return None


def _resolve_life_area(value: str | None) -> str | None:
    normalized = (value or "").strip().lower()
    return normalized if normalized in ("work", "personal") else None


def _audit_filter_parse(payload: _FilterParseInput, draft: TaskFilterDraft) -> TaskFilterDraft:
    """Deterministic post-pass: owned goals, validated dates, clamped values."""
    priority = draft.priority
    if priority is not None and not 1 <= priority <= 5:
        priority = min(5, max(1, priority))
    due_after, due_before = _resolve_window(draft.due_after, draft.due_before, payload.today)
    scheduled_after, scheduled_before = _resolve_window(
        draft.scheduled_after, draft.scheduled_before, payload.today
    )
    # A sentence that says "scheduled" but whose date landed in the due fields
    # ("tasks scheduled for today") is a scheduled window; prefer it over due. A
    # sentence with no scheduling verb keeps its due window untouched.
    mentions_scheduling = "schedul" in payload.text.lower()
    if (
        mentions_scheduling
        and scheduled_after is None
        and scheduled_before is None
        and (due_after is not None or due_before is not None)
    ):
        scheduled_after, scheduled_before = due_after, due_before
        due_after = due_before = None
    return draft.model_copy(
        update={
            "goal_id": _resolve_goal(payload.goals, draft.goal_id, draft.goal_name),
            "goal_name": None,
            "life_area": _resolve_life_area(draft.life_area),
            "priority": priority,
            "due_after": due_after.isoformat() if due_after else None,
            "due_before": due_before.isoformat() if due_before else None,
            "scheduled_after": scheduled_after.isoformat() if scheduled_after else None,
            "scheduled_before": scheduled_before.isoformat() if scheduled_before else None,
        }
    )


_PARSE_FILTER = LLMTask(
    render=_render_filter_parse,
    response_model=TaskFilterDraft,
    audit=_audit_filter_parse,
)


def _to_task_filter(payload: _FilterParseInput, draft: TaskFilterDraft) -> TaskFilter:
    filters = TaskFilter(
        status=draft.status,
        priority=draft.priority,
        life_area=draft.life_area,
        goal_id=draft.goal_id,
        due_after=date.fromisoformat(draft.due_after) if draft.due_after else None,
        due_before=date.fromisoformat(draft.due_before) if draft.due_before else None,
        scheduled_after=date.fromisoformat(draft.scheduled_after)
        if draft.scheduled_after
        else None,
        scheduled_before=(
            date.fromisoformat(draft.scheduled_before) if draft.scheduled_before else None
        ),
        unscheduled=draft.unscheduled,
        recurring=draft.recurring,
        query=draft.query,
    )
    # A sentence that yields no structured narrowing is a plain text search,
    # never an error state.
    if not filters.model_dump(exclude_none=True):
        filters.query = payload.text
    return filters


class TaskFilterParser:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def parse(
        self,
        text: str,
        goals: list[dict] | None = None,
        today: date | None = None,
    ) -> TaskFilter:
        logger.info("Parsing task filter text_len=%d", len(text))
        payload = _FilterParseInput(text=text, goals=goals, today=today)
        draft = await _PARSE_FILTER.run(self.llm, payload)
        return _to_task_filter(payload, draft)
