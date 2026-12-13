"""LLM call telemetry: one ``ai_llm_calls`` row per model call (issue #304).

The Assistant is the product's primary interface, yet nothing measured it: no
token, latency, step or tool-selection data was persisted, so every "measure in
production" follow-up (ADR-0041/0042/0043/0047) was impossible. This module is
the measurement seam.

A call site wraps its model work in :func:`llm_call_scope`, which carries a short
``purpose`` plus whatever context is known (user, conversation, turn/message,
step, tool) and the DB session the row belongs to. :class:`LiteLLMClient` then
writes exactly one row per call — success **or** failure — using LiteLLM's
reported usage when present (NULL otherwise, never a guess) and a monotonic
timer. Prompt and response content is never stored. ``input_tokens`` is the
provider's ``prompt_tokens`` (so it already includes any cached prefix); there is
no separate cache column.

A call made **outside** a scope is deliberately not recorded. Telemetry must not
open a second write transaction against SQLite from inside the caller's
transaction, so the scope supplies the session (or a test ``sink``) and is the
obvious enable switch. The assistant turn is the first instrumented call site;
other purposes (``tool_parse``, ``extraction``, ``task_similarity``,
``weekly_plan``, ``reflection``, …) adopt the same scope incrementally.

A scope without a session or sink (for example a pure prompt-rendering helper)
records nothing; callers that can be measured should pass one.

Retention is :data:`LLM_CALL_RETENTION_DAYS` days, purged daily by the scheduler
through the core-owned retention seam (ADR-0025): metrics are useful for trend
analysis, not forever, and the table should not grow without bound.
"""

from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import anyio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import LLMCall
from app.core.purge import delete_with_dependents

logger = logging.getLogger(__name__)

#: Purpose used when a call site has not labelled its scope yet.
PURPOSE_UNSPECIFIED = "unspecified"
#: Purpose for a Conversation turn model step.
PURPOSE_ASSISTANT_TURN = "assistant_turn"
#: Purpose for the ADR-0039 task-similarity judge (a cheap-tier judgement call
#: made from inside a create, including creates inside a turn).
PURPOSE_TASK_SIMILARITY = "task_similarity"

#: How long a telemetry row is kept. 90 days is enough to compare a change over
#: a release cycle without letting an append-only metrics table grow forever.
LLM_CALL_RETENTION_DAYS = 90

STATUS_OK = "ok"
STATUS_ERROR = "error"

#: A telemetry sink: called with each record instead of (or before) the DB. Tests
#: and offline scripts use this so they never touch the app database.
Sink = Callable[["LLMCallRecord"], Awaitable[None] | None]


@dataclass(frozen=True)
class LLMCallRecord:
    """One model call, as measured. Field names mirror ``ai_llm_calls`` columns."""

    purpose: str
    model: str
    provider: str | None
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int
    status: str
    error_class: str | None = None
    user_id: str | None = None
    conversation_id: str | None = None
    message_id: str | None = None
    step_index: int | None = None
    tool_name: str | None = None


@dataclass
class LLMCallScope:
    """Context carried by :func:`llm_call_scope` for every call inside it."""

    purpose: str = PURPOSE_UNSPECIFIED
    turn_id: str | None = None
    user_id: str | None = None
    conversation_id: str | None = None
    message_id: str | None = None
    step_index: int | None = None
    tool_name: str | None = None
    session: AsyncSession | None = None
    sink: Sink | None = None


_current_scope: ContextVar[LLMCallScope | None] = ContextVar("llm_call_scope", default=None)


@contextmanager
def llm_call_scope(
    purpose: str = PURPOSE_UNSPECIFIED,
    *,
    turn_id: str | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
    message_id: str | None = None,
    step_index: int | None = None,
    tool_name: str | None = None,
    session: AsyncSession | None = None,
    sink: Sink | None = None,
) -> Iterator[LLMCallScope]:
    """Make the enclosed model calls measurable.

    ``turn_id`` is the caller's id for the turn (the user message id for a
    Conversation turn); it fills ``message_id`` unless one is given explicitly.
    """
    scope = LLMCallScope(
        purpose=purpose,
        turn_id=turn_id,
        user_id=user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        step_index=step_index,
        tool_name=tool_name,
        session=session,
        sink=sink,
    )
    token = _current_scope.set(scope)
    try:
        yield scope
    finally:
        _current_scope.reset(token)


def current_scope() -> LLMCallScope | None:
    """The active scope, or ``None`` when the current call is uninstrumented."""
    return _current_scope.get()


async def record_llm_call(
    *,
    model: str,
    provider: str | None,
    latency_ms: int,
    status: str,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    error_class: str | None = None,
    scope: LLMCallScope | None = None,
) -> None:
    """Record one call for a scope; a no-op outside a scope.

    Called by the LLM client. ``scope`` lets a streaming call carry the scope it
    captured when it was created: an SSE turn yields between model chunks, and
    the loop drives each ``__anext__`` in a fresh task context, so a contextvar
    read at recording time would be empty (and resetting it would raise). A
    failure to record must never fail the model call, so delivery errors are
    logged and swallowed.
    """
    if scope is None:
        scope = _current_scope.get()
    if scope is None:
        return

    record = LLMCallRecord(
        purpose=scope.purpose,
        model=model,
        provider=provider,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=latency_ms,
        status=status,
        error_class=error_class,
        user_id=scope.user_id,
        conversation_id=scope.conversation_id,
        message_id=scope.message_id or scope.turn_id,
        step_index=scope.step_index,
        tool_name=scope.tool_name,
    )
    try:
        await _deliver(record, scope)
    except Exception:
        logger.exception(
            "LLM telemetry write failed purpose=%s model=%s", record.purpose, record.model
        )


async def _deliver(record: LLMCallRecord, scope: LLMCallScope) -> None:
    if scope.sink is not None:
        result = scope.sink(record)
        if inspect.isawaitable(result):
            await result
        return
    if scope.session is None:
        logger.debug("LLM call not persisted (no session/sink) purpose=%s", record.purpose)
        return
    scope.session.add(_row(record))
    # Shielded: this runs from a stream's ``finally`` when a client disconnects,
    # under an anyio cancel scope that would otherwise cut the flush off halfway
    # and leave the SQLite connection holding the write lock (#570).
    with anyio.CancelScope(shield=True):
        await scope.session.flush()


def _row(record: LLMCallRecord) -> LLMCall:
    return LLMCall(
        purpose=record.purpose,
        model=record.model,
        provider=record.provider,
        input_tokens=record.input_tokens,
        output_tokens=record.output_tokens,
        latency_ms=record.latency_ms,
        status=record.status,
        error_class=record.error_class,
        user_id=record.user_id,
        conversation_id=record.conversation_id,
        message_id=record.message_id,
        step_index=record.step_index,
        tool_name=record.tool_name,
    )


async def purge_old_llm_calls(db: AsyncSession, *, now: datetime | None = None) -> int:
    """Hard-delete telemetry rows older than :data:`LLM_CALL_RETENTION_DAYS`.

    Delegates the FK-ordered delete to the core-owned retention seam (ADR-0025)
    so this module never introspects other tables. Returns the rows purged.
    """
    cutoff = (now or datetime.now(UTC)) - timedelta(days=LLM_CALL_RETENTION_DAYS)
    result = await db.execute(select(LLMCall.id).where(LLMCall.created_at < cutoff))
    call_ids = list(result.scalars().all())
    if not call_ids:
        return 0

    await delete_with_dependents(db, table=LLMCall.__table__, ids=call_ids)
    await db.flush()
    logger.info("Purged ai_llm_calls count=%d", len(call_ids))
    return len(call_ids)


def model_usage_tokens(usage) -> tuple[int | None, int | None]:
    """LiteLLM ``usage`` → ``(input_tokens, output_tokens)``; NULL when absent."""
    if usage is None:
        return None, None
    return getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None)
