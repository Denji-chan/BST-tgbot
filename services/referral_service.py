"""Referal bonusi: Billz'dan kelgan cheklar asosida. Xarid tranzaksiyasi ichida chaqiriladi, commit qilmaydi.

Bonus avval bot ledger'iga va "outbox"ga (pending) yoziladi, keyin Billz balansiga yuboriladi.
"""

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from services import cashback_service
from services import referral as referral_rules
from services.rules import BusinessRules
from utils.db_api.models import CashbackTransaction, Purchase, Referral, User
from utils.db_api.repositories import pending, purchases, referrals, users


@dataclass(frozen=True)
class ReferralReward:
    referrer: User
    friend: User
    amount: int


async def process_sale(
    session: AsyncSession,
    *,
    friend: User,
    purchase: Purchase,
    now: datetime,
    tz: ZoneInfo,
    business: BusinessRules,
) -> ReferralReward | None:
    """Do'stning birinchi sotuvi shartni bajarsa (>= 300 000), taklif qilganga bonus beradi.

    Birinchi sotuv chegaradan kam bo'lsa, referal yopiladi (rejected).
    """
    referral = await referrals.get_by_referred(session, friend.id, for_update=True)
    if referral is None or referral.status != Referral.STATUS_PENDING:
        return None
    first = await purchases.first_sale_for_user(session, friend.id)
    if first is None or first.id != purchase.id:
        return None

    referral.purchase_id = purchase.id
    referral.resolved_at = now
    if not referral_rules.is_bonus_due(True, purchase.total, business):
        referral.status = Referral.STATUS_REJECTED
        return None

    referrer = await users.get_by_id(session, referral.referrer_id)
    if referrer is None:
        referral.status = Referral.STATUS_REJECTED
        return None

    await cashback_service.add_credit(
        session,
        user_id=referrer.id,
        type_=CashbackTransaction.TYPE_REFERRAL,
        amount=business.referral_bonus,
        now=now,
        tz=tz,
        business=business,
        purchase_id=purchase.id,
    )
    await pending.add(session, referrer.id, business.referral_bonus)
    referral.status = Referral.STATUS_REWARDED
    return ReferralReward(referrer=referrer, friend=friend, amount=business.referral_bonus)


async def process_return(
    session: AsyncSession,
    *,
    friend: User,
    parent_order_id: str,
    now: datetime,
    business: BusinessRules,
) -> int:
    """Bonus berilgan birinchi xarid vozvrat qilinib, chegaradan pastga tushsa, bonusni qaytarib oladi.

    Qaytarib olingan summani qaytaradi (balans 0 dan pastga tushmaydi).
    """
    referral = await referrals.get_by_referred(session, friend.id, for_update=True)
    if referral is None or referral.status != Referral.STATUS_REWARDED or referral.purchase_id is None:
        return 0
    first = await purchases.first_sale_for_user(session, friend.id)
    if first is None or first.id != referral.purchase_id or first.billz_order_id != parent_order_id:
        return 0
    remaining = first.total - await purchases.returned_total_for(session, parent_order_id)
    if remaining >= business.referral_min_purchase:
        return 0

    taken = await cashback_service.debit_available(
        session,
        user_id=referral.referrer_id,
        type_=CashbackTransaction.TYPE_REFERRAL_REVERSAL,
        amount=business.referral_bonus,
        now=now,
    )
    if taken:
        await pending.add(session, referral.referrer_id, -taken)
    referral.status = Referral.STATUS_REVERSED
    referral.resolved_at = now
    return taken
