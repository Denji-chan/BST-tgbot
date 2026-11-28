from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from utils.db_api.models import BillzOrder


async def seen_ids(session: AsyncSession, order_ids: list[str]) -> set[str]:
    if not order_ids:
        return set()
    stmt = select(BillzOrder.billz_order_id).where(BillzOrder.billz_order_id.in_(order_ids))
    return set(await session.scalars(stmt))


async def mark(session: AsyncSession, order_id: str, status: str, user_id: int | None, now: datetime) -> None:
    session.add(BillzOrder(billz_order_id=order_id, status=status, user_id=user_id, processed_at=now))
    await session.flush()
