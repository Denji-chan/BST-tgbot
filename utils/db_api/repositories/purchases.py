from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from utils.db_api.models import Purchase, PurchaseItem


@dataclass(frozen=True)
class ItemData:
    name: str
    quantity: int
    price: int
    amount: int


async def create(
    session: AsyncSession,
    *,
    user_id: int,
    billz_order_id: str,
    billz_parent_order_id: str | None,
    order_number: str,
    order_type: str,
    total: int,
    discount_percent: int,
    cashback_used: int,
    cashback_earned: int,
    paid: int,
    items: list[ItemData],
    created_at: datetime,
    synced_at: datetime,
) -> Purchase:
    purchase = Purchase(
        user_id=user_id,
        billz_order_id=billz_order_id,
        billz_parent_order_id=billz_parent_order_id,
        order_number=order_number,
        order_type=order_type,
        total=total,
        discount_percent=discount_percent,
        cashback_used=cashback_used,
        cashback_earned=cashback_earned,
        paid=paid,
        created_at=created_at,
        synced_at=synced_at,
    )
    session.add(purchase)
    await session.flush()
    for item in items:
        session.add(
            PurchaseItem(
                purchase_id=purchase.id,
                name=item.name[:128],
                quantity=item.quantity,
                price=item.price,
                amount=item.amount,
            )
        )
    await session.flush()
    return purchase


async def get_by_billz_order_id(session: AsyncSession, billz_order_id: str) -> Purchase | None:
    return await session.scalar(select(Purchase).where(Purchase.billz_order_id == billz_order_id))


async def count_sales_for_user(session: AsyncSession, user_id: int) -> int:
    stmt = select(func.count(Purchase.id)).where(Purchase.user_id == user_id, Purchase.order_type == Purchase.TYPE_SALE)
    return int(await session.scalar(stmt) or 0)


async def first_sale_for_user(session: AsyncSession, user_id: int) -> Purchase | None:
    stmt = (
        select(Purchase)
        .where(Purchase.user_id == user_id, Purchase.order_type == Purchase.TYPE_SALE)
        .order_by(Purchase.created_at, Purchase.id)
        .limit(1)
    )
    return await session.scalar(stmt)


async def returned_total_for(session: AsyncSession, parent_order_id: str) -> int:
    """Shu chek bo'yicha qilingan barcha vozvratlar summasi (musbat son)."""
    stmt = select(func.coalesce(func.sum(Purchase.total), 0)).where(
        Purchase.billz_parent_order_id == parent_order_id, Purchase.order_type == Purchase.TYPE_RETURN
    )
    return abs(int(await session.scalar(stmt) or 0))


async def last_for_user(session: AsyncSession, user_id: int, limit: int = 5) -> list[Purchase]:
    stmt = (
        select(Purchase)
        .where(Purchase.user_id == user_id)
        .order_by(Purchase.created_at.desc(), Purchase.id.desc())
        .limit(limit)
    )
    return list(await session.scalars(stmt))


async def items_for(session: AsyncSession, purchase_id: int) -> list[PurchaseItem]:
    stmt = select(PurchaseItem).where(PurchaseItem.purchase_id == purchase_id).order_by(PurchaseItem.id)
    return list(await session.scalars(stmt))


async def stats(session: AsyncSession, since: datetime | None) -> tuple[int, int]:
    """(sotuvlar soni, sotuvlar summasi) davr bo'yicha. Vozvratlar hisobga olinmaydi."""
    stmt = select(func.count(Purchase.id), func.coalesce(func.sum(Purchase.total), 0)).where(
        Purchase.order_type == Purchase.TYPE_SALE
    )
    if since is not None:
        stmt = stmt.where(Purchase.created_at >= since)
    count, total = (await session.execute(stmt)).one()
    return int(count), int(total)
