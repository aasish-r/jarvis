import json
import logging
import re
from dataclasses import dataclass
from datetime import date

from app.ai.llm import LLMClient
from app.ai.runner import LLMTask, Prompt
from app.ai.schemas import ParsedRepeat, ParsedTask

logger = logging.getLogger(__name__)

TASK_PARSE_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Parse the user's natural language input into a structured task.\n\n"
    "Return JSON with:\n"
    "- title: clean task title (imperative form)\n"
    "- priority: 1-5 (1=urgent, 5=someday). Default 3.\n"
    "- due_date: YYYY-MM-DD or null\n"
    "- scheduled_date: YYYY-MM-DD or null (when to do it)\n"
    "- scheduled_time: HH:MM or null\n"
    "- estimated_minutes: integer or null. Infer from context: "
    "'call' → 15, 'research' → 60, 'draft' → 45, 'meeting' → 30, 'buy' → 30. "
    "If user specifies (e.g. '~2hr'), use that.\n"
    "- effort_level: 'light', 'medium', or 'heavy'\n"
    "- effort_category: one of 'deep_work', 'errand', 'admin', 'creative', 'social', 'exercise'\n"
    "- goal_id: if the task clearly relates to a user goal, include the goal id. Otherwise null.\n"
    "- life_area: 'work' or 'personal'. If a matching goal has a life_area, use it.\n"
    "- repeat: the task's schedule when the input says it comes back around, else null. "
    "Two shapes. (a) A named-day rule: freq ('daily', 'weekly' or 'monthly'), interval "
    "(repeat every N periods, default 1), weekdays (weekly only: weekday indexes Monday=0 "
    "through Sunday=6), month_day (monthly only: day 1-31), until (YYYY-MM-DD inclusive or "
    "null), count (total occurrences or null). Examples: 'work out every day' → "
    '{"freq":"daily"}; \'pay rent on the 1st\' → {"freq":"monthly","month_day":1}; '
    '\'meditate on weekdays\' → {"freq":"weekly","weekdays":[0,1,2,3,4]}. '
    "(b) A quota: cadence 'quota', period 'week', target_count N (1-7) — for 'N times a "
    "week' / 'three times a week' when the user does NOT name the days. It plans no day: "
    "any day counts. Never put weekdays on a quota, and never turn a quota into invented "
    "weekdays. If the user names days AND a count ('Tuesdays and Thursdays twice a week'), "
    "use the named-day rule. Never invent a repeat when the input has no schedule "
    "language.\n"
    "- ai_reasoning: brief explanation of how you parsed the input\n\n"
    "Today's date context will be provided. Use it for relative dates ('tomorrow', 'next week')."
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


def _render_task_parse(payload: _TaskParseInput) -> Prompt:
    goals_block = json.dumps(payload.goals, indent=2) if payload.goals else "No active goals."
    today_str = payload.today or "not specified"
    user_msg = (
        f"Today's date: {today_str}\nUser's active goals:\n{goals_block}\n\n"
        f"Task input: {payload.text}"
    )
    return Prompt(system=TASK_PARSE_SYSTEM, user=user_msg)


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


_PARSE_TASK = LLMTask(
    render=_render_task_parse,
    response_model=ParsedTask,
    audit=_audit_task_parse,
)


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
        result = await _PARSE_TASK.run(
            self.llm, _TaskParseInput(text=text, goals=goals, today=today)
        )
        logger.info("Task parsed title=%s", result.title)
        return result
