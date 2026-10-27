"""Quick-add task parse: one tool call of ``tasks.create``, never a create (ADR-0047).

The sentence becomes the *arguments* of a ``tasks.create`` tool call, so the
create vocabulary (title/priority/dates/goal/estimate/repeat) is defined once by
the Capability's schema. The model is asked for the call, not allowed to execute
it; this module validates the arguments and keeps the pre-existing deterministic
post-pass (quota/named-day ownership, goal life area, title cleanup) unchanged.

``ParsedTaskDraft`` therefore inherits ``CreateTaskInput`` and adds only the four
parse-only inference fields the create tool does not carry. Its ``repeat`` is the
create rule with one deliberately loose field (``until`` stays text so the
unchanged audit can ignore an unparseable end instead of failing the parse). The
public ``TaskParser.parse(text, goals, today)`` signature and the ``ParsedTask``
response are unchanged.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date

from pydantic import Field

from app.ai.capabilities.tasks import CreateTaskInput, create_task_capability
from app.ai.llm import LLMClient
from app.ai.parse_tools import (
    PARSE_INSTRUCTION,
    build_tool_shape,
    parse_with_tool,
    render_context,
)
from app.ai.schemas import ParsedRepeat, ParsedTask
from app.domains.tasks.schemas import RepeatRuleInput

logger = logging.getLogger(__name__)

TASK_PARSE_INSTRUCTION = (
    f"{PARSE_INSTRUCTION}\n\n"
    "Fill the task's fields from the sentence:\n"
    "- title: a clean imperative title; strip the schedule language from it.\n"
    "- priority: 1-5 (1=urgent, 5=someday). Default 3.\n"
    "- due_date: the deadline, or null. scheduled_date: the day to do it, or null. "
    "Anchor relative dates ('tomorrow', 'next week') to today's date.\n"
    "- scheduled_time: HH:MM (24h) or null.\n"
    "- estimated_minutes: infer from context: 'call' → 15, 'research' → 60, "
    "'draft' → 45, 'meeting' → 30, 'buy' → 30. Honour an explicit duration.\n"
    "- effort_level: 'light', 'medium', or 'heavy'.\n"
    "- effort_category: one of 'deep_work', 'errand', 'admin', 'creative', "
    "'social', 'exercise'.\n"
    "- goal_id: the id of a user goal the task clearly relates to, else null. "
    "life_area: 'work' or 'personal'; when a matching goal has a life_area, use it.\n"
    "- repeat: the schedule when the sentence says it comes back around, else null. "
    "Two shapes. (a) A named-day rule: freq ('daily', 'weekly' or 'monthly'), "
    "interval (repeat every N periods, default 1), weekdays (weekly only: weekday "
    "indexes Monday=0 through Sunday=6), month_day (monthly only: day 1-31), until "
    "(YYYY-MM-DD inclusive or null), count (total occurrences or null). Examples: "
    "'work out every day' → {\"freq\":\"daily\"}; 'pay rent on the 1st' → "
    '{"freq":"monthly","month_day":1}; \'meditate on weekdays\' → '
    '{"freq":"weekly","weekdays":[0,1,2,3,4]}. (b) A quota: cadence \'quota\', '
    "period 'week', target_count N (1-7) — for 'N times a week' / 'three times a "
    "week' when the user does NOT name the days. It plans no day: any day counts. "
    "Never put weekdays on a quota, and never turn a quota into invented weekdays. "
    "If the user names days AND a count ('Tuesdays and Thursdays twice a week'), use "
    "the named-day rule. Never invent a repeat when the sentence has no schedule "
    "language.\n"
    "- ai_reasoning: one short line explaining how the sentence was parsed."
)


class ParsedRepeatDraft(RepeatRuleInput):
    """The create rule with its one loose parse field.

    ``until`` stays text here (the create tool takes a date) because the shipped
    normalizer already owns that field: it parses an ISO end or ignores an
    unparseable one, so a weak guess degrades to an editable draft instead of
    failing the whole parse.
    """

    until: str | None = Field(
        default=None,
        description="Last occurrence, YYYY-MM-DD inclusive, or null.",
    )


class ParsedTaskDraft(CreateTaskInput):
    """``tasks.create`` arguments plus the four inference fields quick-add keeps.

    The shared fields (title, priority, life_area, goal_id, due/scheduled dates,
    estimated_minutes) are inherited, so their schema is the create tool's. Only
    the parse-only fields below are declared here, plus the one loose repeat end.
    """

    repeat: ParsedRepeatDraft | None = Field(
        default=None,
        # The rule's own description is the create tool's; only the model is
        # narrowed (until as text, see ParsedRepeatDraft).
        description=CreateTaskInput.model_fields["repeat"].description,
    )
    scheduled_time: str | None = Field(
        default=None,
        description="Time of day to do the task, HH:MM (24h), or null.",
    )
    effort_level: str | None = Field(
        default=None,
        description="'light', 'medium', or 'heavy' — the task's expected exertion.",
    )
    effort_category: str | None = Field(
        default=None,
        description=("One of 'deep_work', 'errand', 'admin', 'creative', 'social', 'exercise'."),
    )
    ai_reasoning: str | None = Field(
        default=None,
        description="One short line explaining how the sentence was parsed.",
    )


_TASK_PARSE_SHAPE = build_tool_shape(
    create_task_capability,
    ParsedTaskDraft,
    instruction=TASK_PARSE_INSTRUCTION,
    # A sentence never confirms a duplicate and the response has no description;
    # advertising those create arguments would ask the model to fill dead fields.
    omit=frozenset({"description", "confirm_similar"}),
)

_PARSE_FREQS = frozenset({"daily", "weekly", "monthly"})
_WEEKDAY_INDEXES = frozenset(range(7))

#: "three times a week" / "2x a week" / "once per week". The deterministic pass
#: below owns this phrase so the rule never depends on the model translating it.
_COUNT_PER_WEEK = re.compile(
    r"\b(\d+|once|one|twice|two|thrice|three|four|five|six|seven)"
    r"(?:\s*times?|\s*x|\s*×|\s*days?)?\s*(?:a|per|each|/)\s*week\b",
    re.IGNORECASE,
)
_COUNT_WORDS = {
    "once": 1,
    "one": 1,
    "twice": 2,
    "two": 2,
    "thrice": 3,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
}
#: Named weekdays in the sentence. An explicit day list beats a bare count
#: ("Tuesdays and Thursdays twice a week" is a Tue/Thu rule, not a quota).
_NAMED_WEEKDAYS = re.compile(
    r"\b(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)"
    r"(?:day|sday|nesday|rsday|urday)?s?\b",
    re.IGNORECASE,
)
_NAMED_WEEKDAY_INDEX = {
    "mon": 0,
    "tue": 1,
    "tues": 1,
    "wed": 2,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}


def _count_per_week_target(text: str) -> int | None:
    """The N in explicit "N times a week" language, if the sentence has it."""
    match = _COUNT_PER_WEEK.search(text)
    if match is None:
        return None
    raw = match.group(1).lower()
    count = int(raw) if raw.isdigit() else _COUNT_WORDS.get(raw)
    if count is None or count < 1 or count > 7:
        return None
    return count


def _named_weekdays(text: str) -> list[int] | None:
    """The weekday indexes the sentence names explicitly, if any."""
    found = sorted(
        {_NAMED_WEEKDAY_INDEX[m.group(1).lower()] for m in _NAMED_WEEKDAYS.finditer(text)}
    )
    return found or None


#: Trailing schedule language that must not survive in the task title. The
#: model is asked to clean the title, but a recurring sentence tends to leak
#: "every day" / "3 times a week" into it; the audit owns this deterministically.
_TITLE_SCHEDULE_SUFFIXES = (
    re.compile(
        r"\s+\b(?:every|each)\s+(?:day|morning|evening|night|week|month|weekday)s?\b.*$", re.I
    ),
    re.compile(r"\s+\b(?:daily|weekly|monthly)\b.*$", re.I),
    re.compile(r"\s+\b(?:every other|alternate)\s+(?:day|week|month)\b.*$", re.I),
    re.compile(
        r"\s+\b(?:\d+|once|one|twice|two|thrice|three|four|five|six|seven)"
        r"(?:\s*times?|\s*x|\s*×|\s*days?)?\s*(?:a|per|each|/)\s*"
        r"(?:day|week|month)\b.*$",
        re.I,
    ),
    re.compile(
        r"\s+\bon\s+(?:(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)"
        r"(?:day|sday|nesday|rsday|urday)?s?[\s,]*(?:(?:and|&|\+)\s*)?)+$",
        re.I,
    ),
)


def _clean_title(title: str) -> str:
    """Drop trailing schedule language the model left in a recurring task title."""
    cleaned = title.strip()
    for pattern in _TITLE_SCHEDULE_SUFFIXES:
        candidate = pattern.sub("", cleaned).strip(" .,-")
        if candidate:
            cleaned = candidate
    return cleaned


def _normalize_life_area(value: str | None) -> str:
    if value in {"work", "personal"}:
        return value
    return "personal"


def _life_area_from_goals(goal_id: str | None, goals: list[dict] | None) -> str:
    if goal_id and goals:
        for goal in goals:
            if goal.get("id") == goal_id:
                return _normalize_life_area(goal.get("life_area"))
    return "personal"


def _normalize_repeat(repeat: ParsedRepeat | None) -> dict | None:
    """Coerce the model's schedule guess into the task repeat vocabulary, or drop it.

    Invalid or ambiguous schedule language must never block quick-add: anything
    the shipped repeat control cannot represent becomes ``None``, so the user
    gets the ordinary editable draft and can add a rule themselves. Additive: no
    repeat language means no rule, and every other parsed field is untouched.
    """
    if repeat is None:
        return None
    freq = (repeat.freq or "").strip().lower()
    if freq not in _PARSE_FREQS:
        logger.info("Dropping unsupported parsed repeat freq=%r", repeat.freq)
        return None
    cadence = (repeat.cadence or "").strip().lower()
    if cadence == "quota":
        # A quota names no day: no weekday mask and no monthly day. The count is
        # the only quantity; the period is the Monday-anchored local week.
        target = repeat.target_count
        if not isinstance(target, int) or not 1 <= target <= 7:
            logger.info("Dropping parsed quota target_count=%r", repeat.target_count)
            return None
        period = (repeat.period or "week").strip().lower()
        if period != "week":
            logger.info("Dropping parsed quota period=%r", repeat.period)
            return None
        until: str | None = None
        if repeat.until:
            try:
                until = date.fromisoformat(repeat.until).isoformat()
            except ValueError:
                logger.info("Ignoring unparseable parsed repeat until=%r", repeat.until)
        count = repeat.count if isinstance(repeat.count, int) and repeat.count >= 1 else None
        return {
            "cadence": "quota",
            "period": "week",
            "target_count": target,
            "freq": "weekly",
            "interval": 1,
            "weekdays": None,
            "month_day": None,
            "until": until,
            "count": count,
        }
    interval = repeat.interval if isinstance(repeat.interval, int) and repeat.interval >= 1 else 1
    weekdays: list[int] | None = None
    month_day: int | None = None
    if freq == "weekly":
        weekdays = sorted({day for day in (repeat.weekdays or []) if day in _WEEKDAY_INDEXES})
        if not weekdays:
            logger.info("Dropping parsed weekly repeat without weekdays")
            return None
    elif freq == "monthly":
        if not isinstance(repeat.month_day, int) or not 1 <= repeat.month_day <= 31:
            logger.info("Dropping parsed monthly repeat month_day=%r", repeat.month_day)
            return None
        month_day = repeat.month_day
    until: str | None = None
    if repeat.until:
        try:
            until = date.fromisoformat(repeat.until).isoformat()
        except ValueError:
            logger.info("Ignoring unparseable parsed repeat until=%r", repeat.until)
    count = repeat.count if isinstance(repeat.count, int) and repeat.count >= 1 else None
    return {
        "cadence": "date_set",
        "period": None,
        "target_count": None,
        "freq": freq,
        "interval": interval,
        "weekdays": weekdays,
        "month_day": month_day,
        "until": until,
        "count": count,
    }


@dataclass(frozen=True)
class _TaskParseInput:
    text: str
    goals: list[dict] | None
    today: str | None


def _draft_to_parsed(draft: ParsedTaskDraft) -> ParsedTask:
    """Map the tool-call arguments onto the unchanged ``ParsedTask`` response."""
    repeat: ParsedRepeat | None = None
    if draft.repeat is not None:
        repeat = ParsedRepeat(
            cadence=draft.repeat.cadence,
            period=draft.repeat.period,
            target_count=draft.repeat.target_count,
            freq=draft.repeat.freq,
            interval=draft.repeat.interval,
            weekdays=draft.repeat.weekdays,
            month_day=draft.repeat.month_day,
            until=draft.repeat.until or None,
            count=draft.repeat.count,
        )
    return ParsedTask(
        title=draft.title,
        priority=draft.priority if draft.priority is not None else 3,
        due_date=draft.due_date.isoformat() if draft.due_date else None,
        scheduled_date=draft.scheduled_date.isoformat() if draft.scheduled_date else None,
        scheduled_time=draft.scheduled_time,
        estimated_minutes=draft.estimated_minutes,
        effort_level=draft.effort_level,
        effort_category=draft.effort_category,
        goal_id=draft.goal_id,
        life_area=_normalize_life_area(draft.life_area),
        ai_reasoning=draft.ai_reasoning,
        repeat=repeat,
    )


def _audit_task_parse(payload: _TaskParseInput, result: ParsedTask) -> ParsedTask:
    life_area = _life_area_from_goals(result.goal_id, payload.goals)
    normalized = _normalize_repeat(result.repeat)
    target = _count_per_week_target(payload.text)
    named_days = _named_weekdays(payload.text)
    if target is not None:
        # The phrase is owned deterministically, so "three times a week" is a
        # quota even when the model guessed weekdays or a daily rule. Explicit
        # named days beat the bare count: "Tuesdays and Thursdays twice a week"
        # is a Tue/Thu rule, not a quota.
        if named_days is not None:
            normalized = {
                "cadence": "date_set",
                "period": None,
                "target_count": None,
                "freq": "weekly",
                "interval": 1,
                "weekdays": named_days,
                "month_day": None,
                "until": (normalized or {}).get("until"),
                "count": None,
            }
        else:
            normalized = {
                "cadence": "quota",
                "period": "week",
                "target_count": target,
                "freq": "weekly",
                "interval": 1,
                "weekdays": None,
                "month_day": None,
                "until": (normalized or {}).get("until"),
                "count": None,
            }
    title = _clean_title(result.title) if normalized is not None else result.title
    return result.model_copy(update={"life_area": life_area, "repeat": normalized, "title": title})


class TaskParser:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def parse(
        self,
        text: str,
        goals: list[dict] | None = None,
        today: str | None = None,
    ) -> ParsedTask:
        logger.info("Parsing task text_len=%d", len(text))
        payload = _TaskParseInput(text=text, goals=goals, today=today)
        draft = await parse_with_tool(
            self.llm,
            _TASK_PARSE_SHAPE,
            render_context(text=text, goals=goals, today=today),
        )
        result = _audit_task_parse(payload, _draft_to_parsed(draft))
        logger.info("Task parsed title=%s", result.title)
        return result
