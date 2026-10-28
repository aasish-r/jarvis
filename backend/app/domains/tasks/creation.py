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
   candidates, same conservative judge, same exact-title outage fallback). A
   match means nothing is written; the caller renders the match in its own
   envelope (a REST/device ``409``, the Capability's ``needs_clarification``, a
   staged bell suggestion for a materializer).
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
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import LLMClient
from app.ai.task_similarity import SimilarTaskSummary, find_similar_tasks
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
    """Outcome of one create request: either a write or the matches that stopped it.

    ``detail`` is the dispatcher's create echo today (``task_id``/``title``, the
    series identity for a future-start or quota rule). ``duplicates`` is
    non-empty only when nothing was written because the user already has a task
    with this meaning.
    """

    detail: dict | None = None
    duplicates: tuple[SimilarTaskSummary, ...] = ()

    @property
    def created(self) -> bool:
        return self.detail is not None

    def undo(self) -> TaskCreationUndo | None:
        """The undo for the write just made, or ``None`` when nothing was written."""
        if self.detail is None:
            return None
        return creation_undo(self.detail)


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


async def create_task_request(
    db: AsyncSession,
    user_id: str,
    *,
    payload: dict,
    source: TaskCreationSource = TaskCreationSource.user,
    confirm_similar: bool = False,
    llm: LLMClient | None = None,
) -> TaskCreation:
    """Ask the duplicate question, then create through the one write dispatch."""
    title = (payload.get("title") or "").strip()
    if title and _asks_the_duplicate_question(source, confirm_similar=confirm_similar):
        similar = await find_similar_tasks(
            db,
            user_id,
            title=title,
            description=payload.get("description"),
            llm=llm,
        )
        if similar:
            return TaskCreation(duplicates=tuple(similar))
    detail = await apply_task_action(
        db, user_id, action="create", payload=payload, record_audit=False
    )
    return TaskCreation(detail=detail)
