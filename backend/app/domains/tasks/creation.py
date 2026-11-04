"""The one task-creation service.

Every entry point that can manufacture a task goes through
:func:`create_task_request`: ``POST /api/tasks`` (the Tasks UI), the Assistant's
``tasks.create`` capability, the suggestion materializer (Journal extraction and
fitness capture), and the Android device quick-add route. See
``docs/adr/0051-one-task-creation-path.md`` and
``docs/adr/0039-show-similar-task-before-create.md``.

The service owns both questions a create asks:

1. **"Does the user already have a task with this meaning?"** — the ADR-0039
   duplicate check (``app.ai.task_similarity.find_similar_tasks``: same
   candidates, same conservative judge, same exact-title outage fallback, run on
   the configured cheap tier). The *policy* over the matches is the service's:
   an **open** match means nothing is written; the caller renders it in its own
   envelope (a REST/device ``409``, the Capability's ``needs_clarification``, a
   staged bell suggestion for a materializer). A match **completed inside the
   lookback window** is context only: the create proceeds (a new task is the
   default for an intentional repeat) and the result carries the match plus the
   one context note. Reopening stays available through the existing update route.
2. **"What is the write?"** — the one ``apply_task_action`` create dispatch
   (status default, done-stamp, ``repeat`` anchor + today's row, list insert,
   reminder sync, ``tasks`` Effect). The created write's identity is returned so
   callers derive the one undo path from it (:func:`creation_undo`).

Callers contribute *context*, never their own policy: ``source`` says whether the
ask is the user typing the task now (ask), an extracted item being materialized
(ask), or a staged suggestion the user just approved (already answered — do not
re-ask, ADR-0039).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.active_tasks_context import ACTIVE_TASK_STATUSES
from app.ai.llm import LLMClient, get_llm_client
from app.ai.task_similarity import SimilarTaskSummary, find_similar_tasks
from app.config import settings
from app.core.time import now as user_now
from app.core.time import to_local
from app.domains.tasks.actions import apply_task_action


class TaskCreationSource(StrEnum):
    """The context a create request arrives in.

    The service, not the caller, decides what each context means for the
    duplicate policy: everything asks except a create the user has already
    approved (the retry with ``confirm_similar``, or approving a staged
    suggestion).
    """

    #: The user typed the task now: REST create route, Assistant capability,
    #: Android device quick-add.
    user = "user"
    #: An extracted item being materialized (Journal live/backfill, fitness
    #: capture). The extracted item has not been approved by the user, so the
    #: shared duplicate question still applies.
    extraction = "extraction"
    #: The user approved a staged suggestion; that answer is the user's yes.
    approval = "approval"


@dataclass(frozen=True)
class TaskCreationUndo:
    """The undo a created write derives from, in Capability terms.

    ``capability``/``params`` name a hidden ``tasks.*`` undo Capability; the
    Capability layer maps this onto its ``UndoSpec``. One-off creates undo with
    ``tasks.delete``; a repeating create undoes the whole creation (its anchor
    plus today's occurrence) through ``tasks.discard_series``.
    """

    capability: str
    params: dict


@dataclass(frozen=True)
class TaskCreation:
    """Outcome of one create request.

    ``detail`` is the dispatcher's create echo today (``task_id``/``title``, the
    series identity for a future-start or quota rule). ``duplicates`` is
    non-empty only when nothing was written because the user already has an
    **open** task with this meaning.

    ``completed_match``/``completed_match_note`` are the ADR-0039 amendment's
    context: a same-intent task the user completed inside the lookback window.
    The create still happened (a new task is the default); the caller shows the
    note so an intentional repeat is visible instead of silently duplicated.

    ``already_recorded`` is the one exception to that default: an **extracted**
    *completion* (a Journal/fitness item carrying ``status=done``) that matches a
    task the user completed earlier the same user-local day writes nothing,
    because it is not a repeat — it is the win the board already records. The
    ``completed_match`` then names the row that already holds it.
    """

    detail: dict | None = None
    duplicates: tuple[SimilarTaskSummary, ...] = ()
    completed_match: SimilarTaskSummary | None = None
    completed_match_note: str | None = None
    already_recorded: bool = False

    @property
    def created(self) -> bool:
        return self.detail is not None

    def undo(self) -> TaskCreationUndo | None:
        """The undo for the write just made, or ``None`` when nothing was written."""
        if self.detail is None:
            return None
        return creation_undo(self.detail)


#: Statuses that still mean "this work is open". Shared with the candidate query
#: so the open-vs-completed split can never drift from what the judge is shown.
_OPEN_STATUSES = frozenset(ACTIVE_TASK_STATUSES)


def completed_match_note(days_ago: int) -> str:
    """The one completed-match context line every surface shows.

    "Completed 3 days ago — repeat it or create a new task?": the create already
    happened, so this is context, not a confirmation. A same-day completion reads
    "Completed today" rather than "0 days ago".
    """
    if days_ago <= 0:
        when = "Completed today"
    elif days_ago == 1:
        when = "Completed 1 day ago"
    else:
        when = f"Completed {days_ago} days ago"
    return f"{when} — repeat it or create a new task?"


def similar_tasks_conflict(duplicates: tuple[SimilarTaskSummary, ...]) -> dict:
    """The one ``409`` detail an HTTP create route returns for a duplicate.

    The decision is the service's; this is only its wire envelope, shared by the
    JWT create route and the device quick-add route so the two clients read the
    same payload.
    """
    return {
        "code": "similar_tasks",
        "message": "This looks like a task you already have.",
        "tasks": [task.model_dump(mode="json") for task in duplicates],
    }


def creation_undo(detail: dict) -> TaskCreationUndo:
    """The one undo mapping for a create echo.

    A repeating create is one write: undo removes the whole creation (its
    occurrence rows plus the generating anchor), not just today's row.
    """
    task_id = detail.get("task_id")
    if task_id is not None:
        series_id = detail.get("series_id")
        if series_id is not None:
            return TaskCreationUndo(
                capability="tasks.discard_series",
                params={"series_id": series_id, "occurrence_ids": [task_id]},
            )
        return TaskCreationUndo(capability="tasks.delete", params={"task_id": task_id})
    # A future-start date-set rule or a quota created no row: undo the anchor.
    return TaskCreationUndo(
        capability="tasks.discard_series",
        params={"series_id": detail["series_id"], "occurrence_ids": []},
    )


def _asks_the_duplicate_question(source: TaskCreationSource, *, confirm_similar: bool) -> bool:
    """ADR-0039's policy: ask unless the user already answered.

    ``confirm_similar`` is the "create anyway" retry; ``approval`` is a staged
    suggestion the user just approved. Every other source — including extraction
    materialization — asks the same question so the same words cannot be gated
    on web/chat and silently duplicated from a phone or a fitness capture.
    """
    if confirm_similar:
        return False
    return source is not TaskCreationSource.approval


async def _days_since_completion(db: AsyncSession, user_id: str, completed_at: datetime) -> int:
    """Whole user-local days between the completion and now (never negative)."""
    local_now = await user_now(db, user_id)
    completed_local = to_local(completed_at, local_now.tzinfo)
    return max(0, (local_now.date() - completed_local.date()).days)


def _split_matches(
    similar: list[SimilarTaskSummary],
) -> tuple[tuple[SimilarTaskSummary, ...], tuple[SimilarTaskSummary, ...]]:
    """ADR-0039's open-vs-completed policy, in one place.

    Open work gates the create; a recently completed match is context. The
    candidate query already bounds completions to the lookback window, so any
    non-open match here is "recently completed".
    """
    open_matches = tuple(match for match in similar if match.status in _OPEN_STATUSES)
    completed = tuple(match for match in similar if match.status not in _OPEN_STATUSES)
    return open_matches, completed


async def _completed_today(
    db: AsyncSession, user_id: str, completed: tuple[SimilarTaskSummary, ...]
) -> SimilarTaskSummary | None:
    """The match the user completed earlier the same user-local day, if any.

    Same local day is the line between "the same win" and "a genuine repeat": a
    task crossed off minutes (or hours) ago already records this completion, so a
    second completed row would double-count it on the board and in goal effort.
    A match completed on an earlier day is a repeat the extraction may record.
    """
    for match in completed:
        if match.completed_at is None:
            continue
        if await _days_since_completion(db, user_id, match.completed_at) == 0:
            return match
    return None


async def create_task_request(
    db: AsyncSession,
    user_id: str,
    *,
    payload: dict,
    source: TaskCreationSource = TaskCreationSource.user,
    confirm_similar: bool = False,
    llm: LLMClient | None = None,
) -> TaskCreation:
    """Ask the duplicate question, then create through the one write dispatch.

    An **open** match writes nothing and returns in ``duplicates`` (the caller's
    existing gate). A match the user **completed** inside the lookback window is
    context only: the create proceeds and the result carries the match plus the
    one context note. The judge client is the cheap tier unless the caller
    injected its own (the Assistant capability's ADR-0010 seam).

    One completed match is not context: an **extracted completion** (an item with
    ``status=done``) matching a task completed earlier the same local day. That
    is the win the board already records, so nothing is written and
    ``already_recorded`` reports the row that holds it (the 2026-11-04 duplicate:
    a journal re-extract re-created a crossed-off task as a second done card). A
    create the user asked for keeps the create-with-context default: repeating a
    task is the user's call, not the extractor's.
    """
    title = (payload.get("title") or "").strip()
    completed: tuple[SimilarTaskSummary, ...] = ()
    if title and _asks_the_duplicate_question(source, confirm_similar=confirm_similar):
        similar = await find_similar_tasks(
            db,
            user_id,
            title=title,
            description=payload.get("description"),
            llm=llm or get_llm_client(settings.task_similarity_model),
        )
        open_matches, completed = _split_matches(similar)
        if open_matches:
            return TaskCreation(duplicates=open_matches)
        if source is TaskCreationSource.extraction and payload.get("status") == "done":
            recorded = await _completed_today(db, user_id, completed)
            if recorded is not None:
                return TaskCreation(completed_match=recorded, already_recorded=True)
    detail = await apply_task_action(
        db, user_id, action="create", payload=payload, record_audit=False
    )
    match = completed[0] if completed else None
    note = None
    if match is not None and match.completed_at is not None:
        note = completed_match_note(await _days_since_completion(db, user_id, match.completed_at))
    return TaskCreation(detail=detail, completed_match=match, completed_match_note=note)
