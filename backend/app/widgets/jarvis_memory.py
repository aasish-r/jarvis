from sqlalchemy.ext.asyncio import AsyncSession


async def fetch(db: AsyncSession, user_id: str) -> dict:
    return {"memories": []}
