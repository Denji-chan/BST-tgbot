"""Billz'ga hali yuborilmagan balans o'zgarishlari (outbox).

Bot o'zi qiladigan o'zgarishlar (referal bonusi, kuyish) avval bazaga yoziladi, keyin Billz'ga
yuboriladi. Billz vaqtincha ishlamasa, o'zgarish yo'qolmaydi va keyingi safar qayta yuboriladi.
Kalit: integration_state dagi "pending_delta:<user_id>", qiymat: jami delta (so'm).
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from utils.db_api.models import IntegrationState
from utils.db_api.repositories import state

PREFIX = "pending_delta:"


async def add(session: AsyncSession, user_id: int, delta: int) -> None:
    if delta == 0:
        return
    key = f"{PREFIX}{user_id}"
    current = int(await state.get(session, key) or 0)
    total = current + delta
    if total == 0:
        await state.delete(session, key)
    else:
        await state.set_value(session, key, str(total))


async def all_pending(session: AsyncSession) -> dict[int, int]:
    rows = await session.scalars(select(IntegrationState).where(IntegrationState.key.startswith(PREFIX)))
    return {int(r.key[len(PREFIX) :]): int(r.value) for r in rows}


async def clear(session: AsyncSession, user_id: int) -> None:
    await state.delete(session, f"{PREFIX}{user_id}")
