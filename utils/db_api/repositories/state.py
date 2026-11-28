"""integration_state jadvali: kichik kalit-qiymat ombori."""

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from utils.db_api.base import utcnow
from utils.db_api.models import IntegrationState


async def get(session: AsyncSession, key: str) -> str | None:
    row = await session.get(IntegrationState, key)
    return row.value if row is not None else None


async def set_value(session: AsyncSession, key: str, value: str, now: datetime | None = None) -> None:
    row = await session.get(IntegrationState, key)
    if row is None:
        session.add(IntegrationState(key=key, value=value, updated_at=now or utcnow()))
    else:
        row.value = value
        row.updated_at = now or utcnow()
    await session.flush()


async def delete(session: AsyncSession, key: str) -> None:
    row = await session.get(IntegrationState, key)
    if row is not None:
        await session.delete(row)
        await session.flush()
