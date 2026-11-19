import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Hashable
from contextlib import asynccontextmanager

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

logger = logging.getLogger(__name__)

engine = create_async_engine(settings.database_url, echo=False)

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


async def get_db() -> AsyncIterator[AsyncSession]:
    # Services call db.flush() to materialize writes; commit happens here at request end.
    async with async_session() as session:
        logger.debug("DB session opened")
        try:
            yield session
            await session.commit()
            logger.debug("DB session committed")
        except Exception:
            await session.rollback()
            logger.warning("DB session rolled back")
            raise


@asynccontextmanager
async def get_async_session():
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
