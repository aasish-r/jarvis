import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

logger = logging.getLogger(__name__)

engine = create_async_engine(settings.database_url, echo=False)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def run_post_commit_callbacks(session: AsyncSession) -> None:
    for callback in session.info.pop("post_commit_callbacks", []):
        callback()


async def get_db() -> AsyncIterator[AsyncSession]:
    # Services call db.flush() to materialize writes; commit happens here at request end.
    async with async_session() as session:
        logger.debug("DB session opened")
        try:
            yield session
            await session.commit()
            run_post_commit_callbacks(session)
            logger.debug("DB session committed")
        except Exception:
            await session.rollback()
            session.info.pop("post_commit_callbacks", None)
            logger.warning("DB session rolled back")
            raise


@asynccontextmanager
async def get_async_session():
    async with async_session() as session:
        try:
            yield session
            await session.commit()
            run_post_commit_callbacks(session)
        except Exception:
            await session.rollback()
            session.info.pop("post_commit_callbacks", None)
            raise
