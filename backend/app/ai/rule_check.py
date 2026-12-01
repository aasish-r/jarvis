"""The evening rule check (#552, AC13): did today keep the owner's Planning rules?

Compliance moved from the planner (a model audit on every Planner open) to the
journal. Once a day, inside the evening job (``coaching_digest``), this module
reads the owner's active Planning **rule** memories that apply today, lays them
beside what actually happened (the day's blocks, calendar events and focus
minutes) and asks the model one question: which rule, if any, did today break?

- **One call, or none.** No rule applies today means no call. Every rule is
  checked in that single call; the model names at most one broken rule.
- **Grounded.** The model must cite a fact from the day. An id that is not one of
  today's rules, or a break with no fact, is dropped (the ``audit`` step).
- **Plain words.** The prompt quotes the rule and the fact and asks whether the
  rule is still worth keeping. It never scores or scolds; rules are context, not
  permission (ADR-0060).
- **Failure is silence.** A failed call raises nothing; the journal never shows a
  guess.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.llm import LLMClient, get_llm_client
from app.ai.runner import LLMTask, Prompt
from app.config import settings
from app.core.time import to_local, user_tz
from app.domains.gcal.service import list_events_for_day
from app.domains.memory.models import Memory
from app.domains.memory.service import describe_schedule, domain_memories
from app.domains.mental.service import get_focus_summary
from app.domains.planner.service import list_slots_for_day

logger = logging.getLogger(__name__)

RULE_KIND = "rule"
PLANNING = "planning"

#: The question every rule prompt ends with: the owner decides, Jarvis never judges.
RULE_PROMPT_QUESTION = "Worth keeping the rule?"

# A fact is one short clause ("You had a 9:00 call"); anything longer is trimmed.
_MAX_FACT_CHARS = 160


@dataclass(frozen=True, slots=True)
class RuleBreak:
    """One broken rule, worded for the journal: the fact, then the rule quoted."""

    memory_id: str
    statement: str
    question: str = RULE_PROMPT_QUESTION


class RuleCheckResult(BaseModel):
    """The model's answer: the one rule today broke most clearly, or none."""

    broken_rule_id: str | None = None
    fact: str = ""


@dataclass(frozen=True, slots=True)
class _RuleCheckInput:
    rules: list[Memory]
    blocks: list[str]
    events: list[str]
    focus_minutes: int | None


_SYSTEM = (
    "You check one day of a person's life against the planning rules they set for "
    "themselves. You get today's rules and what happened today: their planned blocks, "
    "their calendar events and their focus minutes.\n"
    "Find a rule that today clearly broke, judged only from the facts given. A rule "
    "is broken only when a listed fact contradicts it (a 9:00 meeting under 'no "
    "meetings before 10'; 90 focus minutes under 'focus 4 hours a day'). Missing "
    "data never breaks a rule.\n"
    "If several rules broke, pick the one the facts show most clearly. If every rule "
    "held, or you are unsure, return broken_rule_id null.\n"
    "When a rule broke, return its id exactly as given and `fact`: one short, plain, "
    "second-person clause stating what happened, with the time or number "
    "(e.g. 'You had a 9:00 call'). No judgement, no advice, no 'you failed'."
)


def _rule_line(rule: Memory) -> str:
    when = describe_schedule(rule.schedule) or "every day"
    return f"- id {rule.id} ({when}): {rule.text}"


def _render(payload: _RuleCheckInput) -> Prompt:
    rules = "\n".join(_rule_line(rule) for rule in payload.rules)
    blocks = "\n".join(payload.blocks) or "- none recorded"
    events = "\n".join(payload.events) or "- none recorded"
    focus = (
        f"{payload.focus_minutes} minutes" if payload.focus_minutes is not None else "not recorded"
    )
    user = (
        f"Today's rules:\n{rules}\n\n"
        f"Planned blocks today:\n{blocks}\n\n"
        f"Calendar events today:\n{events}\n\n"
        f"Focus today: {focus}\n"
    )
    return Prompt(system=_SYSTEM, user=user)


def _audit(payload: _RuleCheckInput, output: RuleCheckResult) -> RuleCheckResult:
    fact = " ".join((output.fact or "").split())[:_MAX_FACT_CHARS].strip().rstrip(".;,")
    known = {rule.id for rule in payload.rules}
    if output.broken_rule_id not in known or not fact:
        return RuleCheckResult(broken_rule_id=None, fact="")
    return RuleCheckResult(broken_rule_id=output.broken_rule_id, fact=fact)


_CHECK_RULES = LLMTask(
    render=_render, response_model=RuleCheckResult, temperature=0.0, audit=_audit
)


def rule_applies_on(rule: Memory, day: date) -> bool:
    """A rule with no weekdays applies every day; otherwise only on its weekdays."""
    schedule = rule.schedule if isinstance(rule.schedule, dict) else None
    raw = (schedule or {}).get("weekdays")
    if not raw:
        return True
    try:
        return day.weekday() in {int(weekday) for weekday in raw}
    except (TypeError, ValueError):
        return True


async def rules_for_day(db: AsyncSession, user_id: str, day: date) -> list[Memory]:
    """The owner's active Planning rule memories that apply on ``day``."""
    return [
        memory
        for memory in await domain_memories(db, user_id, PLANNING)
        if memory.kind == RULE_KIND and rule_applies_on(memory, day)
    ]


def _clock(value: datetime | None, tz: ZoneInfo) -> str:
    return to_local(value, tz).strftime("%H:%M") if value is not None else "?"


async def _day_blocks(db: AsyncSession, user_id: str, day: date, tz: ZoneInfo) -> list[str]:
    lines = []
    for block in await list_slots_for_day(db, user_id, day, include_cancelled=True):
        line = (
            f"- {_clock(block.starts_at, tz)}-{_clock(block.ends_at, tz)} "
            f"{block.title} ({block.block_type}, {block.status})"
        )
        lines.append(line)
    return lines


async def _day_events(db: AsyncSession, user_id: str, day: date, tz: ZoneInfo) -> list[str]:
    try:
        events = await list_events_for_day(db, user_id, day)
    except Exception:
        logger.exception("Rule check could not read the calendar")
        return []
    lines = []
    for event in events:
        title = event.get("summary") or "(no title)"
        if event.get("all_day"):
            lines.append(f"- all day: {title}")
            continue
        start, end = event.get("start_dt"), event.get("end_dt")
        if isinstance(start, datetime) and isinstance(end, datetime):
            lines.append(f"- {_clock(start, tz)}-{_clock(end, tz)} {title}")
    return lines


async def _focus_minutes(db: AsyncSession, user_id: str, day: date) -> int | None:
    try:
        summary = await get_focus_summary(db, user_id, day)
    except Exception:
        logger.exception("Rule check could not read focus minutes")
        return None
    minutes = summary.get("today_focus_minutes")
    return int(minutes) if isinstance(minutes, int) else None


def rule_prompt_statement(fact: str, rule_text: str) -> str:
    """The prompt's statement: the fact, then the rule quoted.

    ``You had a 9:00 call; your rule says “No meetings before 10”.``
    """
    fact = fact.strip().rstrip(".;,")
    rule = " ".join(rule_text.split()).rstrip(".")
    return f"{fact}; your rule says “{rule}”."


async def check_rules(
    db: AsyncSession, user_id: str, day: date, *, llm: LLMClient | None = None
) -> RuleBreak | None:
    """The one rule ``day`` broke, worded for the journal, or ``None``.

    Makes no model call when no Planning rule applies on ``day``, and at most one
    otherwise. Any failure returns ``None``.
    """
    rules = await rules_for_day(db, user_id, day)
    if not rules:
        return None

    tz = await user_tz(db, user_id)
    payload = _RuleCheckInput(
        rules=rules,
        blocks=await _day_blocks(db, user_id, day, tz),
        events=await _day_events(db, user_id, day, tz),
        focus_minutes=await _focus_minutes(db, user_id, day),
    )
    client = llm or get_llm_client(model=settings.simple_model)
    try:
        result = await _CHECK_RULES.run(client, payload)
    except Exception:
        logger.exception("Evening rule check LLM call failed")
        return None
    await log_llm_call(
        db,
        user_id,
        "rule_check",
        f"{len(rules)} rule(s) on {day.isoformat()}",
        result.model_dump(),
        settings.simple_model,
    )

    if result.broken_rule_id is None:
        return None
    rule = next(rule for rule in rules if rule.id == result.broken_rule_id)
    return RuleBreak(memory_id=rule.id, statement=rule_prompt_statement(result.fact, rule.text))


__all__ = [
    "RULE_PROMPT_QUESTION",
    "RuleBreak",
    "RuleCheckResult",
    "check_rules",
    "rule_applies_on",
    "rule_prompt_statement",
    "rules_for_day",
]
