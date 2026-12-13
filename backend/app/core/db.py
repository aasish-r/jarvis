import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Hashable
from contextlib import asynccontextmanager

import anyio
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import settings

logger = logging.getLogger(__name__)

# SQLite connection settings (ADR-0063). WAL lets readers run beside the one
# writer and keeps a reader from blocking a commit; the busy timeout makes a
# second writer wait for the lock instead of failing at once with "database is
# locked"; NORMAL sync is durable across app crashes in WAL mode (a power loss
# can lose only the last commits, never corrupt the file). `foreign_keys` stays
# off on purpose: existing orphan rows (#485) would start failing writes.
SQLITE_BUSY_TIMEOUT_MS = 10_000
SQLITE_PRAGMAS = (
    "PRAGMA journal_mode=WAL",
    f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}",
    "PRAGMA synchronous=NORMAL",
)


def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        for pragma in SQLITE_PRAGMAS:
            cursor.execute(pragma)
    finally:
        cursor.close()


def make_engine(url: str, **kwargs) -> AsyncEngine:
    """Create the app's async engine; a SQLite one sets the pragmas on every connection."""
    created = create_async_engine(url, **kwargs)
    if created.dialect.name == "sqlite":
        event.listen(created.sync_engine, "connect", _set_sqlite_pragmas)
    return created


engine = make_engine(settings.database_url, echo=False)

_PRE_COMMIT_HOOKS = "pre_commit_hooks"

_POST_COMMIT_HOOKS = "post_commit_hooks"

PreCommitHook = Callable[[AsyncSession], Awaitable[None]]
PostCommitHook = Callable[[AsyncSession], Awaitable[None]]


def add_pre_commit_hook(session: AsyncSession, key: Hashable, hook: PreCommitHook) -> None:
    """Run ``hook`` once, inside the transaction, just before ``session`` commits.

    A write that makes a derived view stale (the Money bell mirrors the open
    Money questions) marks the session instead of recomputing per write; one
    reconcile then runs per commit however many rows the transaction touched.
    Hooks are keyed, so marking twice is one run. A hook that writes may mark
    again; the commit drains until no hook is left. Only a :class:`JarvisSession`
    runs them, which every app and test session is.
    """
    session.info.setdefault(_PRE_COMMIT_HOOKS, {})[key] = hook


async def run_pre_commit_hooks(session: AsyncSession) -> None:
    """Drain the session's pre-commit hooks now (``commit`` does this itself)."""
    for _ in range(5):  # a hook that keeps re-marking itself cannot loop forever
        hooks = session.info.pop(_PRE_COMMIT_HOOKS, None)
        if not hooks:
            return
        for hook in hooks.values():
            await hook(session)


def add_post_commit_hook(session: AsyncSession, key: Hashable, hook: PostCommitHook) -> None:
    """Run ``hook`` once, right after ``session`` commits (the session is still open).

    For follow-up work that must see the committed row and must never fail or
    roll back the write that triggered it (an LLM call that learns from a saved
    note). Hooks are keyed, so marking twice is one run; a failing hook is logged
    and swallowed. A hook that writes commits itself. A rollback drops them.
    """
    session.info.setdefault(_POST_COMMIT_HOOKS, {})[key] = hook


async def run_post_commit_hooks(session: AsyncSession) -> None:
    hooks = session.info.pop(_POST_COMMIT_HOOKS, None)
    if not hooks:
        return
    for hook in hooks.values():
        try:
            await hook(session)
        except Exception:
            logger.exception("Post-commit hook failed")
            try:
                await session.rollback()
            except Exception:
                logger.exception("Rollback after a failed post-commit hook failed")


class JarvisSession(AsyncSession):
    """The app's session: ``commit`` runs the keyed pre- and post-commit hooks."""

    async def commit(self) -> None:
        await run_pre_commit_hooks(self)
        await super().commit()
        await run_post_commit_hooks(self)


async_session = async_sessionmaker(engine, class_=JarvisSession, expire_on_commit=False)


def _run_post_commit_callbacks(session) -> None:
    for callback in session.info.pop("post_commit_callbacks", []):
        callback()


@event.listens_for(AsyncSession.sync_session_class, "after_commit")
def _after_commit(session) -> None:
    _run_post_commit_callbacks(session)


@event.listens_for(AsyncSession.sync_session_class, "after_rollback")
def _after_rollback(session) -> None:
    session.info.pop("post_commit_callbacks", None)
    session.info.pop(_POST_COMMIT_HOOKS, None)


#: Upper bound on a shielded rollback. A rollback on a healthy connection takes
#: milliseconds; this only stops a connection already broken by an earlier
#: interrupted call from hanging the request forever.
ROLLBACK_SHIELD_SECONDS = 2


async def _commit_uninterrupted(session: AsyncSession) -> None:
    """Commit; a cancellation arriving meanwhile waits until the commit is done.

    A request or job can be cancelled through an anyio cancel scope (a client
    that disconnects from a stream). anyio cancellation is level-triggered: it
    cancels every later await too, so a commit or the connection teardown after
    it would be cut off halfway, leaving the SQLite connection holding the write
    lock until a restart (#570). Bounded by the busy timeout, so it cannot hang.
    """
    with anyio.CancelScope(shield=True):
        await session.commit()


async def _rollback_uninterrupted(session: AsyncSession) -> None:
    """Roll back and release the connection even while being cancelled (#570)."""
    with anyio.move_on_after(ROLLBACK_SHIELD_SECONDS, shield=True) as scope:
        await session.rollback()
    if scope.cancelled_caught:
        logger.error("DB rollback did not finish in %ss", ROLLBACK_SHIELD_SECONDS)


def _failed_flush(session: AsyncSession) -> BaseException | None:
    """The error a failed flush left on ``session``, or None while it can commit.

    A flush that raises rolls the whole transaction back and leaves the session
    inactive until ``rollback()``. Code that catches that error and carries on
    (the /turn route cancelling the step in flight when its client leaves) hands
    back a session that cannot commit: ``commit`` would raise a
    ``PendingRollbackError`` that only repeats the original's text, which is
    empty for a cancellation. SQLAlchemy keeps the original on the transaction.
    """
    if session.is_active:
        return None
    return getattr(session.sync_session.get_transaction(), "_rollback_exception", None)


async def _finish(session: AsyncSession) -> None:
    """Commit the unit of work, unless an earlier flush already lost it.

    A flush cut off by a cancellation is the expected end of an abandoned step:
    roll back quietly. Any other flush error surfaces as itself.
    """
    failed = _failed_flush(session)
    if isinstance(failed, asyncio.CancelledError):
        await _rollback_uninterrupted(session)
        logger.warning("DB session rolled back: a write was cancelled mid-flush")
        return
    if failed is not None:
        raise failed
    await _commit_uninterrupted(session)
    logger.debug("DB session committed")


async def get_db() -> AsyncIterator[AsyncSession]:
    # Services call db.flush() to materialize writes; commit happens here at request end.
    async with async_session() as session:
        logger.debug("DB session opened")
        try:
            yield session
            await _finish(session)
        except BaseException:
            # BaseException: a cancelled request must release its transaction too.
            await _rollback_uninterrupted(session)
            logger.warning("DB session rolled back")
            raise


@asynccontextmanager
async def get_async_session():
    async with async_session() as session:
        try:
            yield session
            await _finish(session)
        except BaseException:
            await _rollback_uninterrupted(session)
            raise
