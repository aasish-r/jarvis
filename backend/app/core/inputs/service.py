from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import InputSource


async def list_input_sources(
    db: AsyncSession, user_id: str, type_filter: str | None = None, date_filter: date | None = None
) -> list[InputSource]:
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
    return input_source
