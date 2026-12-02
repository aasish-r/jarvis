"""Memory service: durable facts, their weekly recurrence, and scoped loading.

The one derived value in this domain is ``next_occurrence``: the first moment the
fact happens **at or after** the user-local ``now``. It is computed on read from
``schedule`` + the user's timezone and never stored (ADR-0008: the clock is a
read, not data). The Settings surface pre-formats it so the model never does date
math.

Scoped loading (#552, ADR-0060): ``everywhere_memories`` feed every turn (at most
``EVERYWHERE_LIMIT``), ``domain_memories`` feed the tool results tagged with that
domain, and ``search_memories`` is a plain word search over the rest.

Every write emits ``EffectResource.memory``; services flush, routers commit.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import to_naive_utc
from app.domains.memory import private as private_facts
from app.domains.memory.models import (
    MEMORY_CATEGORIES,
    MEMORY_DOMAINS,
    MEMORY_KINDS,
    MEMORY_SOURCES,
    Memory,
    default_domain,
    default_kind,
)
from app.domains.settings.service import get_memory_enabled

logger = logging.getLogger(__name__)

WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTH_LABELS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)

_UPDATABLE_FIELDS = frozenset({"text", "category", "schedule", "domain", "kind", "source_quote"})

PRIVATE_CATEGORY = "private"
EVERYWHERE = "everywhere"
# The hard cap on memories loaded into every turn (ADR-0060, AC6).
EVERYWHERE_LIMIT = 8
_QUOTE_LIMIT = 1000
_SEARCH_LIMIT = 10
# Words too common to tell memories apart in a plain word search.
_SEARCH_STOPWORDS = frozenset(
    {
        "the", "and", "for", "are", "was", "you", "your", "my", "me", "is", "do", "does",
        "did", "what", "when", "where", "which", "who", "how", "with", "about", "that",
        "this", "have", "has", "had", "of", "to", "in", "on", "at", "a", "an", "it", "i",
    }
)  # fmt: skip
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


class EverywhereFull(ValueError):  # noqa: N818 - a refusal result, not an internal fault
    """The refusal of a ninth Everywhere memory (AC6): nothing was written.

    ``current`` lists the Everywhere memories already loaded every turn, oldest
    first, so the caller can ask the owner which one moves to a domain. It is a
    ``ValueError`` so a route that maps refusals to 400 keeps doing so.
    """

    def __init__(self, current: list[Memory]):
        self.current = current
        super().__init__(
            f"Everywhere already holds {EVERYWHERE_LIMIT} memories; "
            "move one to another group first."
        )


def normalize_text(text: str) -> str:
    """Comparison form for idempotent re-remembering (the stored text keeps casing)."""
    return " ".join(str(text).split()).casefold()


def _parse_schedule(schedule: object) -> tuple[set[int], time] | None:
    """Return ``(weekdays, local time)`` for a valid schedule, else ``None``."""
    if not isinstance(schedule, dict):
        return None
    raw_weekdays = schedule.get("weekdays")
    raw_time = schedule.get("time")
    if not isinstance(raw_weekdays, list) or not raw_weekdays:
        return None
    try:
        weekdays = {int(day) for day in raw_weekdays}
    except (TypeError, ValueError):
        return None
    if any(day < 0 or day > 6 for day in weekdays):
        return None
    if not isinstance(raw_time, str):
        return None
    try:
        hour, minute = (int(part) for part in raw_time.split(":"))
        event_time = time(hour, minute)
    except (TypeError, ValueError):
        return None
    duration = schedule.get("duration_minutes")
    if duration is not None and (
        isinstance(duration, bool) or not isinstance(duration, int) or duration < 1
    ):
        return None
    return weekdays, event_time


def _local_wall_time_instants(day: date, event_time: time, tz: ZoneInfo) -> list[datetime]:
    """Instants whose local wall clock is ``day`` at ``event_time``.

    Usually one; a fall-back day has two (both folds) and a spring-forward gap has
    none. In the gap the fact still "happens" that day, so resolve to the first
    instant at or after the nominal wall clock (when the clock passes it).
    """
    naive = datetime.combine(day, event_time)
    valid: list[datetime] = []
    for fold in (0, 1):
        aware = naive.replace(tzinfo=tz, fold=fold)
        round_trips = aware.astimezone(UTC).astimezone(tz).replace(tzinfo=None) == naive
        # Compare by instant: two aware datetimes sharing one tzinfo compare by
        # wall clock, and the two folds of an ambiguous time share a wall clock,
        # so `fold=0/1` would otherwise look like duplicates.
        unique = all(aware.astimezone(UTC) != other.astimezone(UTC) for other in valid)
        if round_trips and unique:
            valid.append(aware)
    if valid:
        return valid

    # Nonexistent local wall time: the UTC instants of the two folds bracket the
    # transition, and the transition instant is the first moment whose local wall
    # clock is at or after ``naive``. Binary search it (bounded by the two folds).
    fold_zero = naive.replace(tzinfo=tz, fold=0).astimezone(UTC)
    fold_one = naive.replace(tzinfo=tz, fold=1).astimezone(UTC)
    low, high = sorted((fold_zero, fold_one))
    while high - low > timedelta(microseconds=1):
        middle = low + (high - low) / 2
        if middle.astimezone(tz).replace(tzinfo=None) >= naive:
            high = middle
        else:
            low = middle
    return [high.astimezone(tz)]


def next_occurrence(schedule: dict | None, now: datetime, tz: ZoneInfo) -> datetime | None:
    """First occurrence of ``schedule`` at or after the user-local ``now``.

    Weekly, Monday=0. Asking Monday for Tue/Fri gives Tuesday; asking Tuesday
    09:00 gives that same Tuesday 10:00; asking Tuesday 11:00 gives Friday. The
    returned datetime is tz-aware in ``tz`` and DST-correct. Invalid or empty
    schedules return ``None``.
    """
    parsed = _parse_schedule(schedule)
    if parsed is None:
        return None
    weekdays, event_time = parsed
    local_now = now.astimezone(tz) if now.tzinfo is not None else now.replace(tzinfo=tz)
    now_utc = local_now.astimezone(UTC)
    for offset in range(8):
        day = local_now.date() + timedelta(days=offset)
        if day.weekday() not in weekdays:
            continue
        candidates = sorted(
            _local_wall_time_instants(day, event_time, tz),
            key=lambda candidate: candidate.astimezone(UTC),
        )
        for candidate in candidates:
            if candidate.astimezone(UTC) >= now_utc:
                return candidate
    return None


def format_next_occurrence(value: datetime | None) -> str | None:
    """The digest/surface form, e.g. ``"Tue 28 Oct, 10:00"`` (no year)."""
    if value is None:
        return None
    return (
        f"{WEEKDAY_LABELS[value.weekday()]} {value.day} "
        f"{MONTH_LABELS[value.month - 1]}, {value.hour:02d}:{value.minute:02d}"
    )


async def list_memories(
    db: AsyncSession, user_id: str, *, status: str | None = "active"
) -> list[Memory]:
    """Owner-scoped list, newest first. ``status=None``/``"all"`` means every status."""
    stmt = select(Memory).where(Memory.user_id == user_id)
    if status is not None and status != "all":
        stmt = stmt.where(Memory.status == status)
    stmt = stmt.order_by(Memory.updated_at.desc(), Memory.created_at.desc(), Memory.id)
    result = await db.execute(stmt)
    memories = list(result.scalars().all())
    logger.debug("Listed memories user=%s status=%s count=%d", user_id, status, len(memories))
    return memories


async def get_memory(db: AsyncSession, user_id: str, memory_id: str) -> Memory | None:
    result = await db.execute(
        select(Memory).where(Memory.id == memory_id, Memory.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def memories_by_ids(
    db: AsyncSession, user_id: str, memory_ids: list[str]
) -> dict[str, Memory]:
    """The owner's memories with these ids, in any status, keyed by id."""
    if not memory_ids:
        return {}
    result = await db.execute(
        select(Memory).where(Memory.user_id == user_id, Memory.id.in_(set(memory_ids)))
    )
    return {memory.id: memory for memory in result.scalars().all()}


async def active_by_source_refs(
    db: AsyncSession, user_id: str, ref_type: str, ref_ids: list[str]
) -> dict[str, Memory]:
    """The active fact each record produced, keyed by record id (owner-scoped)."""
    if not ref_ids:
        return {}
    result = await db.execute(
        select(Memory)
        .where(
            Memory.user_id == user_id,
            Memory.status == "active",
            Memory.source_ref_type == ref_type,
            Memory.source_ref_id.in_(ref_ids),
        )
        .order_by(Memory.updated_at, Memory.id)
    )
    return {memory.source_ref_id: memory for memory in result.scalars() if memory.source_ref_id}


async def active_by_category(db: AsyncSession, user_id: str, category: str) -> list[Memory]:
    """Every active fact in one category, newest first (owner-scoped)."""
    return [m for m in await list_memories(db, user_id, status="active") if m.category == category]


async def _find_active_by_normalized_text(
    db: AsyncSession, user_id: str, normalized: str
) -> Memory | None:
    for memory in await list_memories(db, user_id, status="active"):
        # A private fact's text is only its label; it is written through memory.private.
        if memory.category == PRIVATE_CATEGORY:
            continue
        if normalize_text(memory.text) == normalized:
            return memory
    return None


def _clean_quote(value: object) -> str | None:
    if value is None:
        return None
    quote = " ".join(str(value).split())
    return quote[:_QUOTE_LIMIT] or None


def _check_domain(value: object) -> str:
    if value not in MEMORY_DOMAINS:
        raise ValueError(f"unknown memory domain: {value}")
    return str(value)


def _check_kind(value: object) -> str:
    if value not in MEMORY_KINDS or value == PRIVATE_CATEGORY:
        raise ValueError(f"unknown memory kind: {value}")
    return str(value)


async def _ensure_everywhere_room(db: AsyncSession, user_id: str, memory_id: str | None) -> None:
    """Raise ``EverywhereFull`` when one more Everywhere memory would pass the cap."""
    current = await everywhere_memories(db, user_id)
    if memory_id is not None and any(memory.id == memory_id for memory in current):
        return
    if len(current) >= EVERYWHERE_LIMIT:
        raise EverywhereFull(current)


async def remember(
    db: AsyncSession,
    user_id: str,
    data: dict,
    *,
    source_message_id: str | None = None,
    source_ref: tuple[str, str] | None = None,
) -> Memory:
    """Create a fact, or update the active fact with the same normalized text.

    ``data`` takes ``text`` plus optional ``category``, ``schedule``, ``source``,
    ``domain``, ``kind`` and ``source_quote`` (the owner's words). A missing
    ``domain`` / ``kind`` comes from ``category`` (``models.default_domain`` /
    ``default_kind``); a ``preference`` with no domain goes Everywhere while there
    is room and Looked up after. Naming ``everywhere`` when it already holds
    ``EVERYWHERE_LIMIT`` memories raises ``EverywhereFull`` and writes nothing.

    ``source_ref`` is ``(type, id)`` of the record a self-authored fact was
    distilled from; re-remembering the same text points the fact at the latest one.
    """
    text = " ".join(str(data.get("text", "")).split())
    if not text:
        raise ValueError("memory text is required")
    category = str(data.get("category") or "other")
    if category not in MEMORY_CATEGORIES or category == PRIVATE_CATEGORY:
        raise ValueError(f"unknown memory category: {category}")
    source = str(data.get("source") or "user_stated")
    if source not in MEMORY_SOURCES:
        raise ValueError(f"unknown memory source: {source}")
    schedule = data.get("schedule")
    domain = _check_domain(data["domain"]) if data.get("domain") is not None else None
    kind = _check_kind(data["kind"]) if data.get("kind") is not None else None
    quote = _clean_quote(data.get("source_quote"))

    existing = await _find_active_by_normalized_text(db, user_id, normalize_text(text))
    if domain == EVERYWHERE:
        await _ensure_everywhere_room(db, user_id, existing.id if existing else None)
    if existing is not None:
        existing.text = text
        if "category" in data and data["category"] is not None:
            existing.category = category
        if "schedule" in data:
            existing.schedule = schedule
        if domain is not None:
            existing.domain = domain
        if kind is not None:
            existing.kind = kind
        if quote is not None:
            existing.source_quote = quote
        if source_message_id is not None:
            existing.source_message_id = source_message_id
        if source_ref is not None:
            existing.source_ref_type, existing.source_ref_id = source_ref
        await db.flush()
        await db.refresh(existing)
        logger.info("Memory updated in place on re-remember id=%s user=%s", existing.id, user_id)
        write_effect(EffectResource.memory)
        return existing

    if domain is None:
        domain = default_domain(category)
        if category == "preference":
            room = len(await everywhere_memories(db, user_id)) < EVERYWHERE_LIMIT
            domain = EVERYWHERE if room else "looked_up"
    memory = Memory(
        user_id=user_id,
        text=text,
        category=category,
        domain=domain,
        kind=kind or default_kind(category),
        source_quote=quote,
        schedule=schedule,
        source=source,
        source_message_id=source_message_id,
        source_ref_type=source_ref[0] if source_ref else None,
        source_ref_id=source_ref[1] if source_ref else None,
    )
    db.add(memory)
    await db.flush()
    await db.refresh(memory)
    logger.info("Memory created id=%s user=%s domain=%s", memory.id, user_id, domain)
    write_effect(EffectResource.memory)
    return memory


async def update_memory(db: AsyncSession, memory: Memory, data: dict) -> Memory:
    """Partial edit of text/category/schedule/domain/kind/source_quote.

    An explicit ``schedule=None`` clears the recurrence. Changing ``domain`` moves the
    memory; moving into ``everywhere`` past the cap raises ``EverywhereFull``.
    A private fact (#543) is replaced through ``memory.private.set_private``, never
    edited here, and no fact moves into or out of the ``private`` category.
    """
    if memory.category == PRIVATE_CATEGORY:
        raise ValueError("a private fact is replaced, not edited")
    # Check room before touching any field: a refused move changes nothing (AC6).
    moving_in = data.get("domain") is not None and _check_domain(data["domain"]) == EVERYWHERE
    if moving_in and memory.domain != EVERYWHERE:
        await _ensure_everywhere_room(db, memory.user_id, memory.id)
    for key in data:
        if key not in _UPDATABLE_FIELDS:
            continue
        value = data[key]
        if key == "text":
            if value is None:
                continue
            text = " ".join(str(value).split())
            if not text:
                raise ValueError("memory text must not be blank")
            memory.text = text
        elif key == "category":
            if value is None:
                continue
            if value not in MEMORY_CATEGORIES or value == PRIVATE_CATEGORY:
                raise ValueError(f"unknown memory category: {value}")
            memory.category = value
        elif key == "domain":
            if value is None:
                continue
            memory.domain = _check_domain(value)
        elif key == "kind":
            if value is None:
                continue
            memory.kind = _check_kind(value)
        elif key == "source_quote":
            memory.source_quote = _clean_quote(value)
        else:
            memory.schedule = value
    await db.flush()
    await db.refresh(memory)
    logger.info("Memory updated id=%s user=%s", memory.id, memory.user_id)
    write_effect(EffectResource.memory)
    return memory


async def forget_memory(db: AsyncSession, memory: Memory) -> Memory:
    """Soft-delete: hide the fact from every surface and the digest, keep the row."""
    memory.status = "forgotten"
    memory.forgotten_at = to_naive_utc(datetime.now(UTC))
    await db.flush()
    await db.refresh(memory)
    logger.info("Memory forgotten id=%s user=%s", memory.id, memory.user_id)
    write_effect(EffectResource.memory)
    return memory


async def restore_memory(db: AsyncSession, memory: Memory) -> Memory:
    """Undo a forget: the fact is active (and injected) again.

    A private fact has at most one active row per (field, scope): restoring an
    older value (the Undo of a replace, #543) forgets the one that replaced it.
    An Everywhere memory comes back only while Everywhere has room: past the cap
    it raises ``EverywhereFull`` and nothing changes (AC6).
    """
    if memory.domain == "everywhere" and memory.status != "active":
        await _ensure_everywhere_room(db, memory.user_id, memory.id)
    if memory.category == PRIVATE_CATEGORY and memory.status != "active":
        await db.execute(
            update(Memory)
            .where(
                Memory.user_id == memory.user_id,
                Memory.status == "active",
                Memory.category == PRIVATE_CATEGORY,
                Memory.private_field == memory.private_field,
                func.coalesce(Memory.private_scope, "") == (memory.private_scope or ""),
                Memory.id != memory.id,
            )
            .values(status="forgotten", forgotten_at=to_naive_utc(datetime.now(UTC)))
        )
    memory.status = "active"
    memory.forgotten_at = None
    await db.flush()
    await db.refresh(memory)
    logger.info("Memory restored id=%s user=%s", memory.id, memory.user_id)
    write_effect(EffectResource.memory)
    return memory


async def clear_memories(db: AsyncSession, user_id: str) -> int:
    """Forget every active fact for the owner; returns how many were forgotten."""
    result = await db.execute(
        update(Memory)
        .where(Memory.user_id == user_id, Memory.status == "active")
        .values(status="forgotten", forgotten_at=to_naive_utc(datetime.now(UTC)))
    )
    forgotten = int(result.rowcount or 0)
    await db.flush()
    if forgotten:
        logger.info("Cleared memories user=%s count=%d", user_id, forgotten)
        write_effect(EffectResource.memory)
    return forgotten


def _loaded_order(memory: Memory) -> tuple[datetime, str]:
    # Oldest first and stable: editing a memory is a memory change, but the clock
    # moving on is not, so the order never depends on "now" (AC7).
    return (memory.created_at, memory.id)


async def _active_in_domain(db: AsyncSession, user_id: str, domain: str) -> list[Memory]:
    result = await db.execute(
        select(Memory).where(
            Memory.user_id == user_id,
            Memory.status == "active",
            Memory.domain == domain,
            Memory.category != PRIVATE_CATEGORY,
        )
    )
    return sorted(result.scalars().all(), key=_loaded_order)


async def everywhere_memories(db: AsyncSession, user_id: str) -> list[Memory]:
    """The active Everywhere memories loaded into every turn, oldest first.

    At most ``EVERYWHERE_LIMIT``: writes refuse a ninth, and this read never returns
    more even if a direct write got past the cap. Private facts are never here.
    """
    return (await _active_in_domain(db, user_id, EVERYWHERE))[:EVERYWHERE_LIMIT]


async def domain_memories(db: AsyncSession, user_id: str, domain: str) -> list[Memory]:
    """The active memories of one domain, oldest first (private facts excluded).

    The Assistant attaches these to the first result of a capability tagged with
    ``domain`` in a turn (``Capability.memory_domain``).
    """
    _check_domain(domain)
    return await _active_in_domain(db, user_id, domain)


def _search_words(query: str) -> list[str]:
    words = [word.casefold() for word in _WORD_RE.findall(query or "")]
    return list(
        dict.fromkeys(
            word
            for word in words
            if word not in _SEARCH_STOPWORDS and (len(word) >= 3 or word.isdigit())
        )
    )


async def search_memories(
    db: AsyncSession, user_id: str, query: str, *, limit: int = _SEARCH_LIMIT
) -> list[Memory]:
    """A plain word search over the owner's active, non-private memories (no embeddings).

    Every domain is searched, Looked up included. A memory matches when its text or
    quote contains a query word (a substring, case-insensitive, so "expire" finds
    "expires"); short and common words are ignored. Ranked by how many words
    matched, then most recently updated.
    """
    words = _search_words(query)
    if not words:
        return []
    result = await db.execute(
        select(Memory).where(
            Memory.user_id == user_id,
            Memory.status == "active",
            Memory.category != PRIVATE_CATEGORY,
        )
    )
    scored: list[tuple[int, Memory]] = []
    for memory in result.scalars():
        haystack = f"{memory.text} {memory.source_quote or ''}".casefold()
        score = sum(1 for word in words if word in haystack)
        if score:
            scored.append((score, memory))
    scored.sort(
        key=lambda pair: (pair[0], pair[1].updated_at or pair[1].created_at, pair[1].id),
        reverse=True,
    )
    return [memory for _, memory in scored[:limit]]


def describe_schedule(schedule: dict | None) -> str | None:
    """A clock-free label for a weekly schedule: ``"Mon, Tue at 10:00"``, ``"every day"``.

    Used where the text must not change as time passes (the Everywhere block and the
    attached memories); ``next_occurrence`` is for surfaces that show a date.
    """
    if not isinstance(schedule, dict):
        return None
    try:
        days = sorted({int(day) for day in schedule.get("weekdays") or []})
    except (TypeError, ValueError):
        return None
    if not days or any(day < 0 or day > 6 for day in days):
        return None
    if days == list(range(7)):
        label = "every day"
    elif days == list(range(5)):
        label = "Mon–Fri"
    else:
        label = ", ".join(WEEKDAY_LABELS[day] for day in days)
    raw_time = schedule.get("time")
    if isinstance(raw_time, str) and raw_time:
        label = f"{label} at {raw_time}"
    return label


async def get_memory_enabled_for_user(db: AsyncSession, user_id: str) -> bool:
    """Whether the Assistant may save new facts (kept visible + injected when off)."""
    return await get_memory_enabled(db, user_id)


# --- Private facts in the Conversation (#543) ----------------------------------
#
# The model never sees a private value after the turn that stated it: the per-turn
# context says only which facts are known, and every stored copy of a stated value
# (the user's message, the reply, the tool-call arguments) is masked.

PRIVATE_MASK = "••••"
PRIVATE_CONTEXT_HEADER = (
    "PRIVATE DETAILS THE USER HAS SAVED. Their values are hidden from you and only "
    "code uses them, to open the user's locked statements. Never ask the user to "
    "repeat one, and never guess or repeat a value. If the user asks to see a saved "
    "value, say you cannot read it, and that they can tap Show on that row in "
    "Settings › Memory (What Jarvis knows). The saved details:"
)

_BEFORE = r"(?<![A-Za-z0-9])"
_AFTER = r"(?![A-Za-z0-9])"
_MONTH_WORDS = (
    ("january", "jan"),
    ("february", "feb"),
    ("march", "mar"),
    ("april", "apr"),
    ("may",),
    ("june", "jun"),
    ("july", "jul"),
    ("august", "aug"),
    ("september", "sept", "sep"),
    ("october", "oct"),
    ("november", "nov"),
    ("december", "dec"),
)


def private_fact_line(state: private_facts.PrivateFactState) -> str:
    """One context line for a set fact: its label and "known", never a value."""
    label = state.label
    field_label = private_facts.FIELD_LABELS.get(state.field, state.field)
    if state.field in {"card_last4", "statement_password"} and label not in {
        field_label,
        private_facts.default_label(state.field, state.scope),
    }:
        label = f"{field_label} for {label}"
    return f"- {label}: known"


async def private_context_block(db: AsyncSession, user_id: str) -> str:
    """The per-turn block naming each saved private fact as known; ``""`` when none.

    Built from ``private_state`` (labels and set-flags only), so it decrypts nothing.
    """
    states = await private_facts.private_state(db, user_id)
    if not states:
        return ""
    return "\n".join([PRIVATE_CONTEXT_HEADER, *(private_fact_line(state) for state in states)])


def _date_patterns(value: date) -> list[str]:
    """A date only in forms that carry a separator, a month word, or the full 8 digits.

    A bare run such as ``7490`` (a price) never matches: numeric forms need a
    separator between day, month and year, or all eight zero-padded digits.
    """
    day = rf"0?{value.day}"
    month = rf"0?{value.month}"
    year = rf"(?:{value.year}|{value.year % 100:02d})"
    sep = r"(?P<sep>[/.\-]|\s)"
    day_word = rf"0?{value.day}(?:st|nd|rd|th)?"
    month_word = "(?:" + "|".join(_MONTH_WORDS[value.month - 1]) + r")\.?"
    dd, mm, yyyy = f"{value.day:02d}", f"{value.month:02d}", f"{value.year:04d}"
    return [
        rf"{day}{sep}{month}(?P=sep){year}",
        rf"{month}{sep}{day}(?P=sep){year}",
        rf"{value.year}{sep}{month}(?P=sep){day}",
        rf"{dd}{mm}{yyyy}|{mm}{dd}{yyyy}|{yyyy}{mm}{dd}",
        rf"{day_word}[\s,\-]*(?:of\s+)?{month_word}[\s,\-]*{year}",
        rf"{month_word}[\s,\-]*{day_word}[\s,\-]*{year}",
    ]


def _token(source: str, *, ignore_case: bool = False) -> re.Pattern[str]:
    flags = re.IGNORECASE if ignore_case else 0
    return re.compile(_BEFORE + "(?:" + source + ")" + _AFTER, flags)


def private_value_patterns(field_name: str, value: str) -> list[re.Pattern[str]]:
    """Patterns that find a stated private value in free text, for masking.

    Exact matches only, so masking never eats ordinary words or numbers:

    - a name: the whole word(s), case-insensitive, no separators inside a word;
    - a PAN: the exact token, case-insensitive (spaces only between its 5-4-1 groups);
    - a mobile: the ten digits as one token, or written ``98765 43210`` /
      ``98765-43210``, optionally after ``+91`` / ``91`` / ``0``;
    - a date of birth: only in forms with a separator, a month word, or all 8 digits;
    - anything else (and an invalid value): its literal text as an exact token.

    Never logs anything.
    """
    raw = value.strip() if isinstance(value, str) else ""
    if not raw:
        return []
    try:
        cleaned = private_facts.clean_value(field_name, raw)
    except private_facts.InvalidPrivateFact:
        cleaned = None
    patterns: list[re.Pattern[str]] = []
    if cleaned and field_name in ("first_name", "last_name"):
        words = r"\s+".join(re.escape(word) for word in cleaned.split())
        return [_token(words, ignore_case=True)]
    if cleaned and field_name == "pan":
        grouped = rf"{re.escape(cleaned[:5])}\s?{re.escape(cleaned[5:9])}\s?{re.escape(cleaned[9])}"
        return [_token(grouped, ignore_case=True)]
    if cleaned and field_name == "mobile":
        digits = rf"{cleaned[:5]}[\s\-]?{cleaned[5:]}"
        return [_token(r"(?:\+91[\s\-]?|91[\s\-]?|0)?" + digits)]
    if cleaned and field_name == "date_of_birth":
        patterns.extend(
            _token(source, ignore_case=True)
            for source in _date_patterns(date.fromisoformat(cleaned))
        )
    for literal in dict.fromkeys(item for item in (raw, cleaned) if item):
        patterns.append(_token(re.escape(literal)))
    return patterns


def mask_private_text(text: str, patterns: list[re.Pattern[str]]) -> str:
    """``text`` with every match of ``patterns`` replaced by the mask."""
    for pattern in patterns:
        text = pattern.sub(PRIVATE_MASK, text)
    return text


def private_masker(patterns: list[re.Pattern[str]]) -> Callable[[str], str]:
    """A ``str -> str`` masker over ``patterns`` (identity when there are none)."""
    if not patterns:
        return lambda text: text
    return lambda text: mask_private_text(text, patterns) if text else text
