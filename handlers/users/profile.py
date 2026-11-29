import logging
from datetime import datetime

from aiogram import F, Router
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from data.config import RULES, TIMEZONE
from filters import IsRegistered
from services import billz_sync
from services.billz_sync import BillzGateway
from services.profile_service import get_profile
from utils.db_api.models import Purchase, User
from utils.misc.formatting import esc, fmt_date, local_date, money
from utils.misc.i18n import Translate, i18n
from utils.misc.throttling import rate_limit

router = Router(name="users.profile")
logger = logging.getLogger(__name__)


@router.message(F.text.in_(i18n.variants("btn.profile")), IsRegistered(), flags=rate_limit(2, "profile"))
async def show_profile(message: Message, session: AsyncSession, t: Translate, user: User, billz: BillzGateway) -> None:
    now = datetime.now(TIMEZONE)
    try:
        # Billz'dagi haqiqiy balansni olamiz: chek hisobotga kechikib tushsa ham cashback darhol ko'rinadi
        await billz_sync.refresh_balance(session, billz, user, now, TIMEZONE, RULES)
    except Exception as err:  # Billz ishlamasa ham profil ochiladi
        logger.info("Billz: profil uchun balans yangilanmadi: %s", err)
        await session.rollback()
        await session.refresh(user)  # rollback obyektlarni eskirtiradi
    profile = await get_profile(session, user, now, TIMEZONE)

    if profile.nearest_expiry is None:
        expiry = t("profile.no_expiry")
    else:
        burn_day, amount = profile.nearest_expiry
        expiry = t("profile.expiry", date=fmt_date(burn_day), amount=money(amount))

    if profile.last_purchases:
        lines = [
            t(
                "profile.return_line" if p.order_type == Purchase.TYPE_RETURN else "profile.purchase_line",
                date=fmt_date(local_date(p.created_at, TIMEZONE)),
                total=money(p.total),
                earned=money(p.cashback_earned),
            )
            for p in profile.last_purchases
        ]
        purchases_text = "\n".join(lines)
    else:
        purchases_text = t("profile.no_purchases")

    await message.answer(
        t(
            "profile.text",
            name=esc(user.full_name),
            phone=user.phone,
            customer_id=user.id,
            balance=money(profile.balance),
            expiry=expiry,
            purchases=purchases_text,
        )
    )
