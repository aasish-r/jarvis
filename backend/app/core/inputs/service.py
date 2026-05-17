import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import InputSource

logger = logging.getLogger(__name__)


async def list_input_sources(
    db: AsyncSession, user_id: str, type_filter: str | None = None, date_filter: date | None = None
) -> list[InputSource]:
    logger.debug("Listing inputs user=%s type=%s date=%s", user_id, type_filter, date_filter)
    query = select(InputSource).where(InputSource.user_id == user_id)
    if type_filter:
        query = query.where(InputSource.type == type_filter)
    if date_filter:
        query = query.where(InputSource.date == date_filter)
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_input_source(db: AsyncSession, user_id: str, input_id: str) -> InputSource | None:
    result = await db.execute(
        select(InputSource).where(InputSource.id == input_id, InputSource.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def create_input_source(db: AsyncSession, user_id: str, data: dict) -> InputSource:
    # Extract metadata field if it exists
    metadata = data.pop("metadata", None)
    input_source = InputSource(user_id=user_id, metadata_=metadata, **data)
    db.add(input_source)
    await db.flush()
    logger.info(
        "InputSource created id=%s type=%s user=%s", input_source.id, input_source.type, user_id
    )
    return input_source


async def find_telegram_input_source(
    db: AsyncSession, user_id: str, chat_id: str, telegram_message_id: int
) -> InputSource | None:
    """Look up an existing telegram-typed InputSource by chat_id + message_id.

    Telegram retries webhooks aggressively (every few seconds) when the first
    attempt 5xx's. Without idempotency, a partially-committed first attempt
    plus a successful retry would write duplicate Suggestions / NutritionLogs.

    SQLite JSON is opaque to the SQL layer here, so we filter in Python after a
    cheap chat_id/type prefilter on `metadata_->>'$.chat_id'`-equivalent rows.
    """
    result = await db.execute(
        select(InputSource).where(
            InputSource.user_id == user_id,
            InputSource.type == "telegram",
        )
    )
    for row in result.scalars():
        meta = row.metadata_ or {}
        if (
            str(meta.get("chat_id")) == str(chat_id)
            and meta.get("telegram_message_id") == telegram_message_id
        ):
            return row
    return None
