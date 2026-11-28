import asyncio
import logging
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import func, select, text
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.models import InputSource
from app.core.time import to_local, user_tz
from app.core.time import today as user_today
from app.domains.journal.asked_lines import owner_lines
from app.domains.journal.diff import compute_extraction_targets
from app.domains.journal.models import JournalNote

if TYPE_CHECKING:
    # Imported lazily at the call: the reader imports the Assistant, whose
    # capability registry imports this module (journal.* capabilities).
    from app.ai.journal_reader import JournalReadResult

logger = logging.getLogger(__name__)

# One lock per (user_id, entry_date) serializes the SELECT-then-write section of
# upsert/append inside this process; the DB unique index is the real backstop. Keyed
# per loop because tests run each case on a fresh event loop.
_write_locks: dict[tuple[str, date], asyncio.Lock] = {}
_write_lock_loops: dict[tuple[str, date], asyncio.AbstractEventLoop] = {}

# A second, separate lock serializes *extraction runs* for one entry (the
# debounced job and the nightly sweep). Writes never take it: a save must not
# queue behind an LLM call. Keyed per loop for the same reason as the write lock.
_extraction_locks: dict[tuple[str, date], asyncio.Lock] = {}
_extraction_lock_loops: dict[tuple[str, date], asyncio.AbstractEventLoop] = {}


def _loop_scoped_lock(
    locks: dict[tuple[str, date], asyncio.Lock],
    loops: dict[tuple[str, date], asyncio.AbstractEventLoop],
    user_id: str,
    entry_date: date,
) -> asyncio.Lock:
    """One lock per entry, rebuilt when the running loop changes (test cases)."""
    key = (user_id, entry_date)
    loop = asyncio.get_running_loop()
    lock = locks.get(key)
    if lock is None or loops.get(key) is not loop:
        lock = asyncio.Lock()
        locks[key] = lock
        loops[key] = loop
    return lock


def _write_lock(user_id: str, entry_date: date) -> asyncio.Lock:
    return _loop_scoped_lock(_write_locks, _write_lock_loops, user_id, entry_date)


def extraction_lock(user_id: str, entry_date: date) -> asyncio.Lock:
    """Single-flight guard shared by every path that runs extraction for one entry.

    Held by the debounced scheduler job and the nightly sweep so two runs can
    never interleave on the same entry; the manual extract route joins them in a
    later ticket. ``trigger_extraction`` itself stays lock-free and commit-free.
    """
    return _loop_scoped_lock(_extraction_locks, _extraction_lock_loops, user_id, entry_date)


def _refresh_staleness(entry: InputSource) -> None:
    """An entry is stale exactly when its text differs from the extracted snapshot."""
    if entry.extraction_status not in ("extracted", "stale"):
        return
    if entry.extracted_content is None:
        return  # never extracted (or legacy row): leave the status alone
    entry.extraction_status = "extracted" if entry.content == entry.extracted_content else "stale"


def _schedule_extraction_if_needed(entry: InputSource, user_id: str, entry_date: date) -> None:
    """Debounce one extraction run when this write left something to extract.

    Called from ``upsert_entry``/``append_entry`` after the write lock, so every
    writing path (web autosave, Android ``PUT``, the Assistant's
    ``journal.append``) is covered by one hook. An identical rewrite leaves
    ``content`` equal to the snapshot, schedules nothing, and makes no LLM call.
    The scheduler seam swallows its own failures, so a scheduling problem can
    never fail the save; the nightly sweep is the backstop.
    """
    if not entry.content.strip():
        return
    if entry.extracted_content is not None and entry.content == entry.extracted_content:
        return
    # Late import: the scheduler imports this module lazily, so a module-level
    # import here would still be a cycle.
    from app.core.scheduler import schedule_journal_extraction

    schedule_journal_extraction(user_id, entry_date)


async def _select_entry(db: AsyncSession, user_id: str, entry_date: date) -> InputSource | None:
    result = await db.execute(
        select(InputSource).where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date == entry_date,
        )
    )
    return result.scalar_one_or_none()


async def _get_or_insert_entry(
    db: AsyncSession, user_id: str, entry_date: date, content: str
) -> tuple[InputSource, bool]:
    """Return the entry and whether *this* call created it.

    The insert is conflict-safe so two racing writers converge on one row: the
    winner gets its own row back, the loser re-selects the winner's row.
    """
    entry = await _select_entry(db, user_id, entry_date)
    if entry is not None:
        return entry, False

    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    stmt = (
        sqlite_insert(InputSource)
        .values(user_id=user_id, type="journal", content=content, date=entry_date)
        # The conflict target is the partial journal-only unique index, so the
        # WHERE clause must match it exactly.
        .on_conflict_do_nothing(
            index_elements=["user_id", "type", "date"],
            index_where=text("type = 'journal'"),
        )
    )
    result = await db.execute(stmt)
    entry = await _select_entry(db, user_id, entry_date)
    if entry is None:  # pragma: no cover - the insert always lands a row
        raise RuntimeError("journal entry insert did not converge")
    return entry, result.rowcount == 1


async def upsert_entry(db: AsyncSession, user_id: str, entry_date: date, text: str) -> InputSource:
    async with _write_lock(user_id, entry_date):
        entry, _created = await _get_or_insert_entry(db, user_id, entry_date, text)
        if entry.content != text:
            entry.content = text
            _refresh_staleness(entry)
        await db.flush()
    write_effect(EffectResource.journal)
    logger.info("Journal entry upserted date=%s user=%s id=%s", entry_date, user_id, entry.id)
    await db.refresh(entry)
    _schedule_extraction_if_needed(entry, user_id, entry_date)
    return entry


async def append_entry(db: AsyncSession, user_id: str, entry_date: date, text: str) -> InputSource:
    async with _write_lock(user_id, entry_date):
        entry, created = await _get_or_insert_entry(db, user_id, entry_date, text)
        if not created:
            entry.content = f"{entry.content}\n\n---\n{text}"
            _refresh_staleness(entry)
        await db.flush()
    write_effect(EffectResource.journal)
    logger.info("Journal entry appended date=%s user=%s id=%s", entry_date, user_id, entry.id)
    await db.refresh(entry)
    _schedule_extraction_if_needed(entry, user_id, entry_date)
    return entry


async def get_entry(db: AsyncSession, user_id: str, entry_date: date) -> InputSource | None:
    return await _select_entry(db, user_id, entry_date)


async def list_recent(db: AsyncSession, user_id: str, days: int = 7) -> list[InputSource]:
    logger.debug("Listed recent entries user=%s days=%d", user_id, days)
    result = await db.execute(
        select(InputSource)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
        )
        .order_by(InputSource.date.desc())
        .limit(days)
    )
    return list(result.scalars().all())


async def list_entry_dates(
    db: AsyncSession, user_id: str, from_date: date, to_date: date
) -> list[date]:
    result = await db.execute(
        select(InputSource.date)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date >= from_date,
            InputSource.date <= to_date,
        )
        .order_by(InputSource.date.asc())
    )
    return list(result.scalars().all())


async def list_entries(
    db: AsyncSession, user_id: str, from_date: date, to_date: date
) -> list[InputSource]:
    """The user's entries in an inclusive local-date window, oldest first.

    The read seam behind the Assistant's ``journal.read`` (T2/#301): it returns
    the same rows the Journal page shows (date + text + extraction status) and
    nothing else from ``input_sources``. Read-only — no extraction is scheduled.
    """
    result = await db.execute(
        select(InputSource)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date >= from_date,
            InputSource.date <= to_date,
        )
        .order_by(InputSource.date.asc())
    )
    return list(result.scalars().all())


async def search_entries(
    db: AsyncSession, user_id: str, query: str, *, limit: int = 20
) -> list[InputSource]:
    """Case-insensitive substring search over the user's entries, newest first.

    The read seam behind ``journal.search`` (T2/#301). ``autoescape`` keeps a
    query's ``%``/``_`` literal instead of turning them into LIKE wildcards; the
    caller caps ``limit`` at 20 so one search never dumps the whole journal.
    """
    needle = query.strip().lower()
    if not needle:
        return []
    result = await db.execute(
        select(InputSource)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            func.lower(InputSource.content).contains(needle, autoescape=True),
        )
        .order_by(InputSource.date.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


def _reader_targets(entry: InputSource) -> list[str]:
    """The changed lines the reader may act on: the delta minus "Jarvis asked" lines."""
    targets: list[str] = []
    for segment in compute_extraction_targets(entry.extracted_content, entry.content):
        kept = "\n".join(owner_lines(segment))
        if kept:
            targets.append(kept)
    return targets


async def _read(
    db: AsyncSession,
    user_id: str,
    entry: InputSource,
    targets: list[str],
    *,
    past_day: bool,
) -> "JournalReadResult":
    """Run the Assistant's read of ``targets`` and leave the entry's status behind.

    Marks the entry ``extracting`` first and ``failed`` on a reader error, so
    whichever caller commits afterwards records the failure either way. The
    read runs in a savepoint: a read that fails part-way (a write applied, then
    the next model step raised) is rolled back whole, so committing the
    ``failed`` marker never keeps a partial write that the retry, which targets
    the same delta, would apply a second time. A past day applies nothing and
    every change becomes a needs-your-OK note (AC15).
    """
    entry_id = entry.id
    entry.extraction_status = "extracting"
    await db.flush()
    logger.info("Journal read entry=%s user=%s targets=%d", entry_id, user_id, len(targets))
    from app.ai import journal_reader

    savepoint = await db.begin_nested()
    try:
        result = await journal_reader.read_entry(db, user_id, entry, targets, past_day=past_day)
    except Exception:
        logger.error("Journal read failed entry=%s user=%s", entry_id, user_id)
        # Unconditional: a failed flush leaves the savepoint inactive but still
        # needing its rollback.
        await savepoint.rollback()
        entry.extraction_status = "failed"
        await db.flush()
        raise
    await savepoint.commit()
    return result


async def _finish_read(
    db: AsyncSession,
    user_id: str,
    entry: InputSource,
    content_at_start: str,
    result: "JournalReadResult",
    *,
    past_day: bool,
) -> int:
    """Record the snapshot and status, run the live-day side effects, and declare effects."""
    entry.extraction_status = "extracted"
    entry.extracted_content = content_at_start
    await db.flush()

    # A past day's entry must not complete today's focus habits.
    if not past_day:
        try:
            from app.domains.mental.service import complete_focus_habits_from_journal

            completed = await complete_focus_habits_from_journal(db, user_id, entry)
            logger.info(
                "Journal focus habit auto-completion entry=%s user=%s count=%d",
                entry.id,
                user_id,
                completed,
            )
        except Exception:
            logger.warning(
                "Journal focus habit auto-completion failed entry=%s user=%s",
                entry.id,
                user_id,
                exc_info=True,
            )

    logger.info(
        "Journal read complete entry=%s user=%s call=%s notes=%d settled=%d corrected=%d "
        "applied=%d staged=%d prompts=%d retired=%d",
        entry.id,
        user_id,
        result.made_call,
        len(result.notes_created),
        len(result.notes_settled),
        len(result.notes_corrected),
        len(result.applied_action_ids),
        len(result.staged_pending_action_ids),
        len(result.prompts_added),
        len(result.prompts_retired),
    )
    if result.changed:
        write_effect(EffectResource.journal)
    return len(result.notes_created) + len(result.notes_settled) + len(result.notes_corrected)


async def _written_on(db: AsyncSession, user_id: str, entry: InputSource) -> date:
    """The user-local day of the entry's last write (``updated_at``, stored UTC).

    A later status write only moves it forward, so it never makes writing look
    earlier than it was.
    """
    if "updated_at" in sa_inspect(entry).unloaded:
        await db.refresh(entry, ["updated_at"])
    return to_local(entry.updated_at, await user_tz(db, user_id)).date()


async def _is_past_day(
    db: AsyncSession, user_id: str, entry: InputSource, today: date | None
) -> bool:
    """Whether this read of ``entry`` is a past-day read (AC15).

    With an explicit ``today`` (the backlog) any other day is a past day.
    Without one (the debounced job, the nightly sweep) the read also counts as
    the entry's own day when the writing happened on that day: a debounced read
    that fires just after midnight still reads late-night writing as today's,
    while writing added to yesterday's page after midnight is a past day.
    """
    if today is not None:
        return entry.date != today
    if entry.date == await user_today(db, user_id):
        return False
    return entry.date != await _written_on(db, user_id, entry)


async def trigger_extraction(
    db: AsyncSession, user_id: str, entry: InputSource, *, today: date | None = None
) -> int:
    """Have the Assistant read whatever changed since the last successful read.

    The scheduled job and the nightly sweep call this. Returns how many notes the
    read created, settled or corrected. An unchanged entry makes no reader call
    (AC13). The caller holds ``extraction_lock`` and owns the commit.
    """
    if entry.extraction_status == "extracting":
        logger.info("Journal read already in flight entry=%s user=%s", entry.id, user_id)
        return 0

    targets = _reader_targets(entry)
    if not targets:
        # Nothing new, or only "Jarvis asked" lines: advance the snapshot, no call.
        if entry.extraction_status != "extracted" or entry.extracted_content != entry.content:
            entry.extraction_status = "extracted"
            entry.extracted_content = entry.content
            await db.flush()
        logger.info("Journal read skipped (no new lines) entry=%s user=%s", entry.id, user_id)
        return 0

    # Decided before the read marks the entry ``extracting``, so that status
    # write cannot move the "last write" forward.
    past_day = await _is_past_day(db, user_id, entry, today)
    content_at_start = entry.content
    result = await _read(db, user_id, entry, targets, past_day=past_day)
    return await _finish_read(db, user_id, entry, content_at_start, result, past_day=past_day)


async def _recover_stuck_extractions(
    db: AsyncSession,
    user_id: str,
    *,
    now: datetime | None = None,
    oldest_date: date | None = None,
) -> int:
    """Reset reads whose process died mid-flight.

    ``extracting`` is a single-flight guard, but only the run that set it clears
    it. A crash, deploy or process kill between that write and the commit would
    otherwise strand the entry forever — the nightly sweep skips ``extracting``
    — and its text would never be read. The model stamps ``updated_at`` when the
    run marks the row, so an old-enough row is a crashed run, not an in-flight
    one.
    """
    stale_before = (now or datetime.now(UTC).replace(tzinfo=None)) - timedelta(
        minutes=settings.journal_extraction_stuck_minutes
    )
    query = select(InputSource).where(
        InputSource.user_id == user_id,
        InputSource.type == "journal",
        InputSource.extraction_status == "extracting",
        InputSource.updated_at < stale_before,
    )
    if oldest_date is not None:
        query = query.where(InputSource.date >= oldest_date)
    entries = list((await db.scalars(query)).all())
    for entry in entries:
        entry.extraction_status = "pending"
    if entries:
        await db.flush()
        logger.info("Recovered stuck journal read user=%s count=%d", user_id, len(entries))
    return len(entries)


_MINEABLE_STATUSES = ("pending", "stale", "failed")


async def extract_journal_backlog_for_user(
    db: AsyncSession, user_id: str, *, today: date | None = None
) -> dict[str, int]:
    """Read one user's recent unread journal entries, newest first.

    A read used to run only at write time and in a today-only nightly sweep, so
    an entry whose run never completed — a deploy killed it, it failed — stayed
    unread forever. This pass is the durable backstop for those recent misses:
    ``pending``/``stale``/``failed`` entries within
    ``journal_backlog_max_age_days`` (7) are read in bounded slices.

    Journal history is deliberately **not** replayed: an entry older than the
    window stays unread (the per-entry "Read this entry" is the explicit way).
    An entry older than the user's today reads as a past day, so it only adds
    needs-your-OK notes and applies nothing. Each entry commits on its own, so
    one failure never aborts the pass.
    """
    on = today if today is not None else await user_today(db, user_id)
    oldest_date = on - timedelta(days=settings.journal_backlog_max_age_days)
    recovered = await _recover_stuck_extractions(db, user_id, oldest_date=oldest_date)
    if recovered:
        await db.commit()

    candidate_ids = list(
        (
            await db.scalars(
                select(InputSource.id)
                .where(
                    InputSource.user_id == user_id,
                    InputSource.type == "journal",
                    InputSource.extraction_status.in_(_MINEABLE_STATUSES),
                    InputSource.date >= oldest_date,
                )
                .order_by(InputSource.date.desc(), InputSource.id.desc())
                .limit(settings.journal_backlog_entries_per_pass)
            )
        ).all()
    )

    read = 0
    noted = 0
    for entry_id in candidate_ids:
        if noted >= settings.journal_backlog_items_per_pass:
            break  # the rest stay pending for the next nightly pass
        entry = await db.scalar(select(InputSource).where(InputSource.id == entry_id))
        if entry is None:
            continue
        entry_date = entry.date
        try:
            async with extraction_lock(user_id, entry_date):
                # Re-read under the lock: the debounced job may have finished
                # this entry while the pass was selecting it.
                entry = await db.scalar(select(InputSource).where(InputSource.id == entry_id))
                if entry is None or entry.extraction_status not in _MINEABLE_STATUSES:
                    await db.commit()
                    continue
                noted += await trigger_extraction(db, user_id, entry, today=on)
            await db.commit()
            read += 1
        except Exception:
            # ``_read`` rolls its savepoint back and marks the entry ``failed``
            # before raising, so this commits only that marker (the next pass
            # retries it), then isolates.
            try:
                await db.commit()
            except Exception:
                await db.rollback()
            logger.exception("Journal backlog read failed entry=%s user=%s", entry_id, user_id)

    logger.info(
        "Journal read backlog user=%s read=%d notes=%d recovered=%d",
        user_id,
        read,
        noted,
        recovered,
    )
    return {"entries": read, "staged": noted, "recovered": recovered}


async def _noted_lines(db: AsyncSession, user_id: str, entry: InputSource) -> set[str]:
    """Every source line that already carries a margin note on this entry."""
    rows = await db.scalars(
        select(JournalNote.source_line).where(
            JournalNote.user_id == user_id, JournalNote.entry_date == entry.date
        )
    )
    return {line.strip() for line in rows.all()}


async def read_past_entry(db: AsyncSession, user_id: str, entry: InputSource) -> int:
    """The Assistant reads a past day's whole entry on request ("Read this entry").

    The owner's explicit ask for an older entry. It reads the whole text as one
    past-day read, so it only proposes needs-your-OK notes (AC15). A line that
    already carries a note, in any state, is not sent again: asking twice never
    duplicates a note or offers a second "Do it" for something already applied
    or answered. With nothing left it makes no call. The caller holds
    ``extraction_lock`` and owns the commit.
    """
    content_at_start = entry.content
    noted = await _noted_lines(db, user_id, entry)
    lines = [line for line in owner_lines(content_at_start) if line.strip() not in noted]
    targets = ["\n".join(lines)] if any(line.strip() for line in lines) else []
    if not targets:
        entry.extraction_status = "extracted"
        entry.extracted_content = content_at_start
        await db.flush()
        return 0
    past_day = entry.date != await user_today(db, user_id)
    result = await _read(db, user_id, entry, targets, past_day=past_day)
    return await _finish_read(db, user_id, entry, content_at_start, result, past_day=past_day)


async def rebuild_extraction(db: AsyncSession, user_id: str, entry: InputSource) -> int:
    """Read a whole entry again (alias kept for callers of the old rebuild)."""
    return await read_past_entry(db, user_id, entry)
