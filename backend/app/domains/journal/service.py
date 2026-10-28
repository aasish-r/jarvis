import asyncio
import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.extraction_items import coerce_extracted_items
from app.ai.extraction_pipeline import enrich_meal_items, extract_items
from app.ai.llm import get_llm_client
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.models import InputSource
from app.core.time import today as user_today
from app.domains.goals.service import list_goals
from app.domains.journal.diff import compute_extraction_targets
from app.domains.journal.receipts import (
    create_receipt,
    created_item,
    source_ref,
)
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.service import (
    create_suggestion,
    materialize_or_stage_extracted_item,
)

logger = logging.getLogger(__name__)

# Judge retry policy: a transient judge outage must not silently recreate every
# item. Three attempts total, then the run aborts with nothing created.
JUDGE_MAX_ATTEMPTS = 3

# Record kinds a corrected (edited) item may replace outright. Everything else
# is skipped when it duplicates an already-materialized record.
MEASUREMENT_KINDS = {"sleep", "weight", "meal", "workout", "mood"}

# Types whose approval mutates an EXISTING row rather than creating a row derived
# from this entry. A rebuild has nothing to restore for them, and replaying them
# would re-apply an action the user already saw take effect.
_REBUILD_NON_RECORD_TYPES = frozenset({"task_action", "task_update"})

# Extraction modes. ``live`` is the ordinary write-time path: a confident item is
# materialized and the rest waits in the bell. ``backfill`` reconciles an old
# entry for review only — it stages the entry's pending action items as ordinary
# suggestions and never materializes history silently.
LIVE_MODE = "live"
BACKFILL_MODE = "backfill"
_BACKFILL_DATE_FIELDS = ("scheduled_date", "due_date")

# A historical entry is review noise if it arrives at the same confidence the
# live path would already treat as weak; the backlog keeps only items the
# extractor itself is reasonably sure are actions.
BACKFILL_MIN_CONFIDENCE = 0.6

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


async def _clear_direct_records_for_journal_source(
    db: AsyncSession, user_id: str, input_source_id: str
) -> None:
    """Replace records derived from this journal source on re-extraction."""
    from app.domains.events.models import GenericEvent
    from app.domains.fitness.models import PhysicalFitnessLog
    from app.domains.fitness.weight_models import WeightLog
    from app.domains.goals.models import GoalProgress
    from app.domains.health.models import HealthOccurrence
    from app.domains.learnings.models import LearningEvidence
    from app.domains.mental.models import MentalFitnessLog
    from app.domains.nutrition.models import NutritionLog
    from app.domains.sleep.models import SleepLog
    from app.domains.tasks.models import Task

    source_links = (
        (Task, Task.source_id),
        (PhysicalFitnessLog, PhysicalFitnessLog.source_id),
        (WeightLog, WeightLog.source_id),
        (NutritionLog, NutritionLog.source_id),
        (SleepLog, SleepLog.source_id),
        (MentalFitnessLog, MentalFitnessLog.source_id),
        (GenericEvent, GenericEvent.source_id),
        (GoalProgress, GoalProgress.source_id),
        (LearningEvidence, LearningEvidence.input_source_id),
        (HealthOccurrence, HealthOccurrence.source_journal_id),
    )
    for model, source_column in source_links:
        records = (
            await db.scalars(
                select(model).where(
                    model.user_id == user_id,
                    source_column == input_source_id,
                )
            )
        ).all()
        for record in records:
            await db.delete(record)
    await db.flush()


def _record_specs():
    """(kind, model, source_column, summarize) for every materialized record kind.

    Late-bound imports keep this module's import graph unchanged. ``LearningEvidence``
    is intentionally absent: it has no ``matched_record`` kind (a re-extracted
    evidence item is deduped as ``learning``).
    """
    from app.domains.events.models import GenericEvent
    from app.domains.fitness.models import PhysicalFitnessLog
    from app.domains.fitness.weight_models import WeightLog
    from app.domains.goals.models import GoalProgress
    from app.domains.health.models import HealthOccurrence
    from app.domains.learnings.models import Learning
    from app.domains.mental.models import MentalFitnessLog
    from app.domains.nutrition.models import NutritionLog
    from app.domains.sleep.models import SleepLog
    from app.domains.tasks.models import Task

    return (
        ("task", Task, Task.source_id, lambda r: f"{r.title} — {r.status}"),
        (
            "workout",
            PhysicalFitnessLog,
            PhysicalFitnessLog.source_id,
            lambda r: f"{r.date} {r.exercise_name or r.log_type}",
        ),
        ("weight", WeightLog, WeightLog.source_id, lambda r: f"{r.date} {r.weight_kg}kg"),
        (
            "meal",
            NutritionLog,
            NutritionLog.source_id,
            lambda r: f"{r.date} {r.meal_type} {r.description}",
        ),
        (
            "sleep",
            SleepLog,
            SleepLog.source_id,
            lambda r: f"{r.date} bed {r.bed_time or '—'} wake {r.wake_time or '—'}",
        ),
        (
            "mood",
            MentalFitnessLog,
            MentalFitnessLog.source_id,
            lambda r: f"{r.date} {r.session_type}",
        ),
        ("event", GenericEvent, GenericEvent.source_id, lambda r: f"{r.date} {r.title}"),
        (
            "goal_progress",
            GoalProgress,
            GoalProgress.source_id,
            lambda r: f"goal {r.goal_id} {r.date} {(r.note or '')[:80]}",
        ),
        ("learning", Learning, Learning.input_source_id, lambda r: r.title),
        (
            "health",
            HealthOccurrence,
            HealthOccurrence.source_journal_id,
            lambda r: (r.note or r.source_excerpt or "")[:80],
        ),
    )


async def _dedup_records_context(
    db: AsyncSession, user_id: str, input_source_id: str
) -> list[dict]:
    """Compact summaries of every record already materialized for this journal day.

    The judge uses these to recognise a re-extracted item that is already a real
    row (a task, a sleep log, …) rather than a pending suggestion.
    """
    context: list[dict] = []
    for kind, model, source_column, summarize in _record_specs():
        rows = (
            await db.scalars(
                select(model).where(
                    model.user_id == user_id,
                    source_column == input_source_id,
                )
            )
        ).all()
        for row in rows:
            context.append({"kind": kind, "id": row.id, "summary": summarize(row)})
    return context


async def _fetch_owned_record(
    db: AsyncSession, user_id: str, input_source_id: str, kind: str, record_id: str
):
    """Re-fetch a record by id, scoped to the user and this journal source.

    Guards a targeted replace against a stale id the judge may have echoed: a row
    that moved to another source (a manual takeover) must never be deleted.
    """
    for spec_kind, model, source_column, _summarize in _record_specs():
        if spec_kind != kind:
            continue
        return await db.scalar(
            select(model).where(
                model.id == record_id,
                model.user_id == user_id,
                source_column == input_source_id,
            )
        )
    return None


def _receipt_item_for(
    record: object, label: str, entry_id: str, prior_record_ids: set[str]
) -> dict | None:
    """The receipt item for a row this run actually created, else ``None``.

    A materializer can hand back a pre-existing row instead of creating one (a
    manual weight log already confirmed for the day, an identical learning), so
    the receipt must not claim it: only rows that did not exist before the run
    and that hang off this entry qualify.
    """
    if record is None or getattr(record, "id", None) in prior_record_ids:
        return None
    if source_ref(record) != entry_id:
        return None
    return created_item(record, label)


def _normalize_body(text: str | None) -> str:
    return " ".join((text or "").lower().split())


def _dedupe_items(items: list) -> list:
    """Drop later items that repeat an earlier (type + normalized body_text)."""
    seen: set[tuple[str, str]] = set()
    deduped: list = []
    for item in items:
        key = (item.type, _normalize_body(item.body_text))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _pending_similar_task_ids(suggestions: list) -> set[str]:
    """Task ids already named by a pending duplicate-review suggestion.

    A cross-day duplicate is staged once per user; re-running extraction (a
    rebuild or an edit) must not add a second identical pending review item.
    """
    ids: set[str] = set()
    for suggestion in suggestions:
        if suggestion.type != "task":
            continue
        similar_task = (suggestion.parsed_data or {}).get("similar_task")
        if isinstance(similar_task, dict) and similar_task.get("id"):
            ids.add(similar_task["id"])
    return ids


async def _extract_items(
    db: AsyncSession, user_id: str, entry: InputSource, targets: list[str]
) -> list:
    """Run the typed extraction pipeline for one entry and return its deduped items.

    Marks the entry ``extracting`` first and ``failed`` on a pipeline error, so
    whichever caller commits afterwards records the failure either way. The
    pipeline already drops malformed/invented items at the model boundary; the
    post-enrichment pass re-checks the enriched shape (macros, calories) before
    anything is reconciled.
    """
    entry.extraction_status = "extracting"
    await db.flush()

    logger.info("Extraction run entry=%s user=%s targets=%d", entry.id, user_id, len(targets))

    llm = get_llm_client(settings.extraction_model)

    goals = await list_goals(db, user_id)
    goals_context = [
        {"id": g.id, "name": g.name, "description": g.description, "why": g.why} for g in goals
    ]

    try:
        result = await extract_items(
            db,
            user_id,
            entry.content,
            goals=goals_context,
            today=entry.date,
            targets=targets,
            llm=llm,
        )
        await log_llm_call(
            db,
            user_id,
            "extract",
            entry.content[:500],
            {"item_count": len(result.items)},
            settings.extraction_model,
            source_id=entry.id,
        )
    except Exception:
        logger.error("Extraction failed entry=%s user=%s", entry.id, user_id)
        entry.extraction_status = "failed"
        await db.flush()
        raise

    result.items = await enrich_meal_items(db, user_id, result.items, llm=llm)
    result.items = coerce_extracted_items(result.items, source_date=entry.date)
    result.items = _dedupe_items(result.items)

    return result.items


async def trigger_extraction(db: AsyncSession, user_id: str, entry: InputSource) -> int:
    """Extract whatever changed since the last successful run.

    The scheduled job and the nightly sweep call this; the manual endpoint runs
    :func:`rebuild_extraction` instead. The caller holds ``extraction_lock`` and
    owns the commit.
    """
    if entry.extraction_status == "extracting":
        logger.info("Extraction already in flight entry=%s user=%s", entry.id, user_id)
        return 0

    targets = compute_extraction_targets(entry.extracted_content, entry.content)
    if not targets:
        if entry.extraction_status == "stale":
            entry.extraction_status = "extracted"
            await db.flush()
        logger.info("Extraction skipped (no new content) entry=%s user=%s", entry.id, user_id)
        return 0

    logger.info("Extraction triggered entry=%s user=%s targets=%d", entry.id, user_id, len(targets))
    content_at_start = entry.content
    items = await _extract_items(db, user_id, entry, targets)
    return await _reconcile_items(db, user_id, entry, items, content_at_start)


async def _recover_stuck_extractions(
    db: AsyncSession,
    user_id: str,
    *,
    now: datetime | None = None,
    oldest_date: date | None = None,
) -> int:
    """Reset extraction runs whose process died mid-flight.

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
        logger.info("Recovered stuck journal extraction user=%s count=%d", user_id, len(entries))
    return len(entries)


_MINEABLE_STATUSES = ("pending", "stale", "failed")


async def extract_journal_backlog_for_user(
    db: AsyncSession, user_id: str, *, today: date | None = None
) -> dict[str, int]:
    """Extract one user's recent unextracted journal entries, newest first.

    Extraction used to run only at write time and in a today-only nightly sweep,
    so an entry whose run never completed — a deploy killed the run, the run
    failed — stayed unread forever. This pass is the durable backstop for those
    recent misses: ``pending``/``stale``/``failed`` entries within
    ``journal_backlog_max_age_days`` (7) are extracted in bounded slices, so a
    first deployment cannot flood the bell.

    Journal history is deliberately **not** replayed: an entry older than the
    window stays unextracted (the per-entry "Extract insights" rebuild is the
    explicit way to process it). An entry older than the user's today but inside
    the window reconciles in ``backfill`` mode: its pending action items become
    ordinary bell suggestions and its already-past dates are dropped. Today's
    entry keeps the live path. Each entry commits on its own, so one failure
    never aborts the pass.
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

    extracted = 0
    staged = 0
    for entry_id in candidate_ids:
        if staged >= settings.journal_backlog_items_per_pass:
            break  # the rest stay pending for the next nightly pass
        entry = await db.scalar(select(InputSource).where(InputSource.id == entry_id))
        if entry is None:
            continue
        entry_date = entry.date
        mode = LIVE_MODE if entry_date >= on else BACKFILL_MODE
        try:
            async with extraction_lock(user_id, entry_date):
                # Re-read under the lock: the debounced job may have finished
                # this entry while the pass was selecting it.
                entry = await db.scalar(select(InputSource).where(InputSource.id == entry_id))
                if entry is None or entry.extraction_status not in _MINEABLE_STATUSES:
                    await db.commit()
                    continue
                targets = compute_extraction_targets(entry.extracted_content, entry.content)
                if not targets:
                    if not entry.content.strip() or entry.extraction_status == "stale":
                        entry.extraction_status = "extracted"
                        entry.extracted_content = entry.content
                    await db.commit()
                    continue
                content_at_start = entry.content
                items = await _extract_items(db, user_id, entry, targets)
                staged += await _reconcile_items(
                    db,
                    user_id,
                    entry,
                    items,
                    content_at_start,
                    mode=mode,
                    today=on,
                )
            await db.commit()
            extracted += 1
        except Exception:
            # ``_extract_items`` marks the entry ``failed`` before raising, so
            # commit that marker (the next pass retries it), then isolate.
            try:
                await db.commit()
            except Exception:
                await db.rollback()
            logger.exception(
                "Journal backlog extraction failed entry=%s user=%s", entry_id, user_id
            )

    logger.info(
        "Journal extraction backlog user=%s extracted=%d staged=%d recovered=%d",
        user_id,
        extracted,
        staged,
        recovered,
    )
    return {"entries": extracted, "staged": staged, "recovered": recovered}


def _backfill_parsed_data(item, on: date) -> dict:
    """Task data for a historical entry: reviewable, never overdue on arrival.

    A date the entry named resolved against the entry's own day, so by the time a
    months-old entry is backfilled it is in the past. Keep it as provenance and
    let the approved task land undated in the backlog instead of being born
    overdue (an overdue task would immediately raise a check-back, #183).
    """
    data = dict(item.parsed_data or {})
    data["backfill"] = True
    for field in _BACKFILL_DATE_FIELDS:
        raw = data.get(field)
        resolved = coaching_suggestions.parse_date(raw)
        if resolved is not None and resolved < on:
            data[f"original_{field}"] = raw
            data[field] = None
    return data


async def _stage_backfill_task(db: AsyncSession, user_id: str, entry: InputSource, item, on: date):
    """Stage one historical action item as an ordinary pending suggestion.

    The card shows the engine's clean task title; the sentence it came from is
    kept in ``parsed_data.source_text`` as provenance. (Live extraction keeps
    its own body copy — this clean-up is only for the backfill card.)
    """
    parsed = _backfill_parsed_data(item, on)
    title = str(parsed.get("title") or "").strip()
    if title:
        parsed["source_text"] = item.body_text
    return await create_suggestion(
        db,
        user_id,
        {
            "input_source_id": entry.id,
            "type": "task",
            "body_text": title or item.body_text,
            "parsed_data": parsed,
            "goal_id": item.goal_id,
            "confidence": item.confidence,
        },
    )


async def _reconcile_items(
    db: AsyncSession,
    user_id: str,
    entry: InputSource,
    items: list,
    content_at_start: str,
    *,
    mode: str = LIVE_MODE,
    today: date | None = None,
) -> int:
    """Judge the extracted items against what already exists, then write.

    Owns the dedup decisions, the materialization, the audit log, the snapshot
    and the final status. ``items`` are what the engine found for this run.

    In ``backfill`` mode only pending ``task`` items survive: they are staged as
    ordinary bell suggestions (review, never silent history). Already-derived
    tasks/suggestions for this entry — at any age — are skipped by the same
    source-scoped judge context the live path uses.
    """
    from app.ai.schemas import JudgeDecision
    from app.ai.suggestion_judge import SuggestionJudge
    from app.domains.suggestions.service import (
        list_by_input_source,
        list_pending,
        update_suggestion,
    )

    on: date | None = None
    if mode == BACKFILL_MODE:
        on = today if today is not None else await user_today(db, user_id)
        items = [
            item
            for item in items
            if item.type == "task"
            and str((item.parsed_data or {}).get("status") or "") != "done"
            and item.confidence >= BACKFILL_MIN_CONFIDENCE
        ]

    existing = await list_by_input_source(db, user_id, entry.id)
    records = await _dedup_records_context(db, user_id, entry.id)
    active_tasks = None
    if any(item.type == "task" for item in items):
        # Cross-day dedupe sees active work *and* work recently closed, so a
        # chore mentioned again after completion is not re-created.
        from app.ai.active_tasks_context import get_duplicate_check_tasks_context

        try:
            active_tasks = await get_duplicate_check_tasks_context(db, user_id)
        except Exception:
            logger.exception("Failed to load duplicate-check tasks context user=%s", user_id)
            active_tasks = None

    # The judge must also run for a multi-item batch: one engine response can
    # carry the same intent twice, and that is only detectable by comparing the
    # new items with each other.
    judge_called = bool(items) and (
        bool(existing) or bool(records) or bool(active_tasks) or len(items) > 1
    )
    if judge_called:
        judge_llm = get_llm_client(settings.simple_model)
        judge = SuggestionJudge(judge_llm)
        decisions = None
        last_exc: Exception | None = None
        for attempt in range(1, JUDGE_MAX_ATTEMPTS + 1):
            try:
                decisions = await judge.judge(
                    existing, items, records=records, active_tasks=active_tasks
                )
                logger.info("Judge returned %d decisions", len(decisions))
                break
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "Judge attempt %d/%d failed entry=%s user=%s",
                    attempt,
                    JUDGE_MAX_ATTEMPTS,
                    entry.id,
                    user_id,
                    exc_info=True,
                )
        if decisions is None:
            # No fallback: a judge outage aborts the run with nothing created.
            logger.error(
                "Judge failed after %d attempts entry=%s user=%s",
                JUDGE_MAX_ATTEMPTS,
                entry.id,
                user_id,
            )
            entry.extraction_status = "failed"
            await db.flush()
            raise last_exc if last_exc is not None else RuntimeError("Judge failed")
    else:
        decisions = [
            JudgeDecision(new_index=i, match_id=None, merge_preferred=None)
            for i in range(len(items))
        ]

    decisions_by_index = {d.new_index: d for d in decisions}
    counters = {
        "new_created": 0,
        "updated_in_place": 0,
        "skipped_pending": 0,
        "skipped_approved": 0,
        "skipped_dismissed": 0,
        "skipped_record": 0,
        "replaced_record": 0,
        "skipped_duplicate": 0,
        "staged_duplicate": 0,
    }

    valid_record_ids = {(r["kind"], r["id"]) for r in records}
    prior_record_ids = {r["id"] for r in records}
    valid_task_ids = {t["id"] for t in (active_tasks or [])}
    # One receipt per live run that created rows; staged suggestions are
    # counted beside them, never listed as created.
    created_items: list[dict] = []
    pending_suggestions = 0
    # Staging a cross-day duplicate must be idempotent across runs; resolved
    # lazily on the first duplicate so ordinary runs pay no extra query.
    pending_similar_task_ids: set[str] | None = None

    def _matched_is_valid(matched: dict) -> bool:
        kind = matched.get("kind")
        record_id = matched.get("id")
        if not kind or not record_id:
            return False
        if kind == "task":
            return record_id in valid_task_ids or ("task", record_id) in valid_record_ids
        return (kind, record_id) in valid_record_ids

    for i, item in enumerate(items):
        decision = decisions_by_index.get(i) or JudgeDecision(
            new_index=i, match_id=None, merge_preferred=None
        )
        if decision.duplicate_of_new_index is not None:
            # An earlier item in this batch owns the row; never materialize the
            # same intent twice in one run.
            counters["skipped_duplicate"] += 1
            continue
        match = next((s for s in existing if s.id == decision.match_id), None)

        if match is not None:
            if mode == BACKFILL_MODE and match.status != "dismissed":
                # The entry already produced this suggestion (any age): pending
                # means it is in the bell, approved means the user took it. A
                # row dismissed by or for the retired miner (or by the user when
                # the card was junk) must not veto its clean replacement.
                counters["skipped_pending"] += 1
                continue
            if match.status == "approved":
                counters["skipped_approved"] += 1
                continue
            if match.status == "dismissed":
                counters["skipped_dismissed"] += 1
                continue

            # match is pending
            if decision.merge_preferred == "new":
                await update_suggestion(
                    db,
                    match,
                    {
                        "body_text": item.body_text,
                        "parsed_data": item.parsed_data,
                        "goal_id": item.goal_id,
                        "confidence": item.confidence,
                    },
                )
                counters["updated_in_place"] += 1
            else:
                counters["skipped_pending"] += 1
            continue

        matched = decision.matched_record
        if matched and _matched_is_valid(matched):
            if mode == BACKFILL_MODE:
                # Already a real record/task derived from this entry (any age).
                counters["skipped_record"] += 1
                continue
            kind = matched["kind"]
            if kind == "task" and ("task", matched["id"]) not in valid_record_ids:
                # Cross-day duplicate: the matched task lives outside this
                # entry, so it is neither re-created nor silently dropped —
                # stage a pending suggestion the user can approve or dismiss.
                if pending_similar_task_ids is None:
                    pending_similar_task_ids = _pending_similar_task_ids(
                        await list_pending(db, user_id)
                    )
                if matched["id"] in pending_similar_task_ids:
                    # The same duplicate is already waiting in the bell.
                    counters["skipped_pending"] += 1
                    continue
                matched_task = next(
                    (t for t in (active_tasks or []) if t["id"] == matched["id"]), {}
                )
                parsed_data = dict(item.parsed_data or {})
                parsed_data["title"] = parsed_data.get("title") or item.body_text
                parsed_data["similar_task"] = {
                    "id": matched["id"],
                    "reference_number": matched_task.get("reference_number"),
                    "title": matched_task.get("title"),
                    "status": matched_task.get("status"),
                }
                await create_suggestion(
                    db,
                    user_id,
                    {
                        "input_source_id": entry.id,
                        "type": "task",
                        "body_text": item.body_text,
                        "parsed_data": parsed_data,
                        "goal_id": item.goal_id,
                        "confidence": item.confidence,
                    },
                )
                pending_similar_task_ids.add(matched["id"])
                counters["staged_duplicate"] += 1
                pending_suggestions += 1
                continue
            if kind in MEASUREMENT_KINDS and decision.merge_preferred == "new":
                row = await _fetch_owned_record(db, user_id, entry.id, kind, matched["id"])
                if row is not None:
                    await db.delete(row)
                    await db.flush()
                    replaced = await materialize_or_stage_extracted_item(
                        db, user_id, item, entry.id
                    )
                    counters["replaced_record"] += 1
                    if replaced.suggestion is not None:
                        pending_suggestions += 1
                    else:
                        replaced_item = _receipt_item_for(
                            replaced.record, item.body_text, entry.id, prior_record_ids
                        )
                        if replaced_item is not None:
                            created_items.append(replaced_item)
                    continue
            counters["skipped_record"] += 1
            continue

        if mode == BACKFILL_MODE:
            assert on is not None
            await _stage_backfill_task(db, user_id, entry, item, on)
            counters["new_created"] += 1
            continue

        outcome = await materialize_or_stage_extracted_item(db, user_id, item, entry.id)
        if outcome.suggestion:
            counters["new_created"] += 1
            pending_suggestions += 1
        else:
            created = _receipt_item_for(outcome.record, item.body_text, entry.id, prior_record_ids)
            if created is not None:
                created_items.append(created)

    logger.info(
        "Extraction complete entry=%s user=%s mode=%s created=%d updated=%d "
        "skipped_pending=%d skipped_approved=%d skipped_dismissed=%d "
        "skipped_record=%d replaced_record=%d skipped_duplicate=%d "
        "staged_duplicate=%d",
        entry.id,
        user_id,
        mode,
        counters["new_created"],
        counters["updated_in_place"],
        counters["skipped_pending"],
        counters["skipped_approved"],
        counters["skipped_dismissed"],
        counters["skipped_record"],
        counters["replaced_record"],
        counters["skipped_duplicate"],
        counters["staged_duplicate"],
    )

    # Only log a judge audit entry when we actually called the judge
    if judge_called:
        await log_llm_call(
            db,
            user_id,
            "judge",
            f"{len(existing)} existing, {len(items)} new",
            counters,
            settings.simple_model,
            source_id=entry.id,
        )

    # The receipt is written in the same transaction as the rows it names, so a
    # rolled-back run can never leave a receipt for records that do not exist.
    if created_items:
        await create_receipt(
            db,
            user_id,
            entry.id,
            items=created_items,
            suggestion_count=pending_suggestions,
        )

    entry.extraction_status = "extracted"
    entry.extracted_content = content_at_start
    await db.flush()

    # A backfilled historical entry must not complete today's focus habits.
    if mode == LIVE_MODE:
        try:
            from app.domains.mental.service import complete_focus_habits_from_journal

            completed_habits = await complete_focus_habits_from_journal(db, user_id, entry)
            logger.info(
                "Journal focus habit auto-completion entry=%s user=%s count=%d",
                entry.id,
                user_id,
                completed_habits,
            )
        except Exception:
            logger.warning(
                "Journal focus habit auto-completion failed entry=%s user=%s",
                entry.id,
                user_id,
                exc_info=True,
            )

    write_effect(EffectResource.journal)
    write_effect(EffectResource.suggestions)
    return counters["new_created"] + counters["updated_in_place"] + counters["staged_duplicate"]


async def rebuild_extraction(db: AsyncSession, user_id: str, entry: InputSource) -> int:
    """Deterministically rebuild everything derived from this entry's text.

    A manual rebuild runs the engine on the whole entry first, then clears this
    entry's derived rows and replays only the approved proposals whose item is
    still present, from their stored ``parsed_data`` (no LLM). That is what
    keeps an approved task alive across a rebuild while letting a paragraph the
    user deleted take its derived row with it. Items that were replayed are not
    judged again.

    The caller owns the commit and holds ``extraction_lock``: a failure midway
    must roll back, so the clear + replay never leave a half-rebuilt entry.
    """
    from app.domains.suggestions.service import approve_suggestion, list_by_input_source

    content_at_start = entry.content
    targets = [content_at_start.strip()] if content_at_start.strip() else []
    if not targets:
        entry.extraction_status = "extracted"
        entry.extracted_content = content_at_start
        await db.flush()
        logger.info("Rebuild skipped (empty entry) entry=%s user=%s", entry.id, user_id)
        return 0

    items = await _extract_items(db, user_id, entry, targets)

    approved = sorted(
        (s for s in await list_by_input_source(db, user_id, entry.id) if s.status == "approved"),
        key=lambda s: s.created_at or datetime.min,
    )
    by_key = {(item.type, _normalize_body(item.body_text)): i for i, item in enumerate(items)}
    to_replay: list[tuple[int, object]] = []
    for suggestion in approved:
        if suggestion.type in _REBUILD_NON_RECORD_TYPES:
            continue
        index = by_key.get((suggestion.type, _normalize_body(suggestion.body_text)))
        if index is not None:
            to_replay.append((index, suggestion))

    await _clear_direct_records_for_journal_source(db, user_id, entry.id)
    # The cleared rows lived in every derived table; tell every surface.
    write_effect(EffectResource.journal)

    replayed: set[int] = set()
    for index, suggestion in to_replay:
        try:
            await approve_suggestion(db, suggestion)
            replayed.add(index)
        except ValueError:
            logger.warning(
                "Rebuild replay skipped invalid suggestion id=%s type=%s user=%s",
                suggestion.id,
                suggestion.type,
                user_id,
                exc_info=True,
            )

    remaining = [item for i, item in enumerate(items) if i not in replayed]
    logger.info(
        "Rebuild entry=%s user=%s items=%d replayed=%d",
        entry.id,
        user_id,
        len(items),
        len(replayed),
    )
    return await _reconcile_items(db, user_id, entry, remaining, content_at_start)
