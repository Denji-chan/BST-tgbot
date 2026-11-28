"""APScheduler vazifalari (Asia/Tashkent vaqti bilan):

- har 2 daqiqada  - Billz: kutilayotgan balans o'zgarishlarini yuborish, yangi cheklarni olish, mijozga chek
- har 10 daqiqada - Billz'ga hali bog'lanmagan mijozlarni bog'lash
- 00:05 har kuni  - muddati o'tgan cashbackni kuydirish va Billz balansidan ayirish
- 03:00 har kuni  - Billz balansi bilan bot ledger'ini solishtirish
- 10:00 har kuni  - tug'ilgan kun tabriki va chegirma haqida xabar
- 20:00 har kuni  - 60/90/120 kun kelmagan mijozlarga xabar
- 25-sana 10:00   - adminlarga oylik to'lov eslatmasi

Har bir xabar notification_logs orqali bir marta yuboriladi (bot qayta ishga tushsa ham).
"""

import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from data.config import DEVELOPER_ID
from services import billz_sync, birthday_service, reengagement_service, template_service
from services import birthday as birthday_rules
from services.billz_sync import BillzGateway
from services.rules import BusinessRules
from services.templates import render
from utils.billz_api.errors import BillzAuthError, BillzError
from utils.db_api.models import Purchase
from utils.db_api.repositories import admins, cashback, notifications
from utils.misc.formatting import esc, fmt_date, money
from utils.misc.i18n import Translator
from utils.misc.receipts import customer_receipt, return_receipt
from utils.notify_users import send_to_user

logger = logging.getLogger(__name__)
SEND_PAUSE = 0.05  # xabarlar orasida (Telegram limitidan ancha past)
PAYMENT_KIND = "payment_reminder"


async def alert_developer(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    translator: Translator,
    tz: ZoneInfo,
    kind: str,
    key: str,
    **kwargs,
) -> None:
    """Developer'ga ogohlantirish. Bir xil muammo 6 soatda bir martadan ko'p yuborilmaydi."""
    now = datetime.now(tz)
    bucket = f"{now:%Y-%m-%d}-{now.hour // 6}"
    async with session_factory() as session:
        if await notifications.was_sent(session, kind, bucket):
            return
        dev = await admins.get_by_telegram_id(session, DEVELOPER_ID)
        lang = dev.language if dev else translator.default
        try:
            await bot.send_message(DEVELOPER_ID, translator.get(lang, key, **kwargs))
        except TelegramAPIError as err:
            logger.warning("Developer'ga ogohlantirish yuborilmadi: %s", err)
        await notifications.mark_sent(session, kind, bucket, now)
        await session.commit()


async def send_sync_notices(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    translator: Translator,
    report: billz_sync.SyncReport,
) -> None:
    async with session_factory() as session:
        for n in report.notices:
            t = translator.bind(n.language)
            if n.order_type == Purchase.TYPE_RETURN:
                text = return_receipt(t, n.items, n.total, n.cashback_used, n.cashback_earned, n.balance)
            else:
                text = customer_receipt(t, n.items, n.total, n.cashback_used, n.paid, n.cashback_earned, n.balance)
            await send_to_user(bot, session, n.telegram_id, text)
            await asyncio.sleep(SEND_PAUSE)
        for r in report.rewards:
            t = translator.bind(r.referrer_language)
            text = t(
                "referral.bonus_received", name=esc(r.friend_name), amount=money(r.amount), balance=money(r.balance)
            )
            await send_to_user(bot, session, r.referrer_telegram_id, text)
            await asyncio.sleep(SEND_PAUSE)


async def billz_sync_job(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    translator: Translator,
    tz: ZoneInfo,
    business: BusinessRules,
    api: BillzGateway,
    shop_ids: list[str] | None,
) -> None:
    try:
        await billz_sync.push_pending(session_factory, api)
        report = await billz_sync.sync_orders(session_factory, api, datetime.now(tz), tz, business, shop_ids)
    except BillzAuthError as err:
        logger.error("Billz: ruxsat xatosi: %s", err)
        await alert_developer(bot, session_factory, translator, tz, "billz_auth", "billz.alert_auth", status=err.status)
        return
    except BillzError as err:
        logger.warning("Billz sinxronizatsiyasi bajarilmadi: %s", err)
        await alert_developer(
            bot, session_factory, translator, tz, "billz_down", "billz.alert_down", error=esc(str(err))
        )
        return
    if report.processed or report.errors:
        logger.info(
            "Billz: %s chek ko'rildi, %s yozildi, %s o'tkazildi, %s xato",
            report.rows,
            report.processed,
            report.skipped,
            report.errors,
        )
    await send_sync_notices(bot, session_factory, translator, report)


async def billz_link_job(
    session_factory: async_sessionmaker[AsyncSession], tz: ZoneInfo, business: BusinessRules, api: BillzGateway
) -> None:
    try:
        linked = await billz_sync.link_unlinked(session_factory, api, datetime.now(tz), tz, business)
    except BillzError as err:
        logger.warning("Billz: mijozlarni bog'lash bajarilmadi: %s", err)
        return
    if linked:
        logger.info("Billz: %s mijoz bog'landi", linked)


async def expire_cashback_job(
    session_factory: async_sessionmaker[AsyncSession], tz: ZoneInfo, api: BillzGateway
) -> None:
    try:
        burned = await billz_sync.expire_and_push(session_factory, api, datetime.now(tz))
    except BillzError as err:
        # Kuyish bazaga yozilgan, Billz'ga keyingi sinxronizatsiyada yuboriladi
        logger.warning("Billz: kuygan cashback hozircha yuborilmadi: %s", err)
        return
    if burned:
        logger.info("Cashback kuydi: %s mijoz, jami %s so'm", len(burned), sum(burned.values()))


async def reconcile_job(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    translator: Translator,
    tz: ZoneInfo,
    business: BusinessRules,
    api: BillzGateway,
) -> None:
    try:
        report = await billz_sync.reconcile(session_factory, api, datetime.now(tz), tz, business)
    except BillzError as err:
        logger.warning("Billz: solishtirish bajarilmadi: %s", err)
        return
    logger.info("Billz solishtirish: %s tekshirildi, %s tuzatildi", report.checked, report.fixed)
    if report.fixed or report.failed:
        await alert_developer(
            bot,
            session_factory,
            translator,
            tz,
            "billz_reconcile",
            "billz.reconcile_report",
            checked=report.checked,
            fixed=report.fixed,
            plus=money(report.plus),
            minus=money(report.minus),
            failed=report.failed,
        )


async def birthday_job(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    translator: Translator,
    tz: ZoneInfo,
    business: BusinessRules,
) -> None:
    today = datetime.now(tz).date()
    async with session_factory() as session:
        for user in await birthday_service.birthday_users(session, today):
            key = birthday_service.notification_key(user.id, today)
            if await notifications.was_sent(session, birthday_service.NOTIFICATION_KIND, key):
                continue
            t = translator.bind(user.language)
            text = t(
                "birthday.greeting",
                name=user.first_name,
                percent=business.birthday_discount_percent,
                until=fmt_date(birthday_rules.window_end(user.birth_date, today.year, business.birthday_extra_days)),
            )
            await send_to_user(bot, session, user.telegram_id, text, parse_mode=None)
            await notifications.mark_sent(session, birthday_service.NOTIFICATION_KIND, key, datetime.now(tz))
            await session.commit()
            await asyncio.sleep(SEND_PAUSE)


async def reengagement_job(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    translator: Translator,
    tz: ZoneInfo,
    business: BusinessRules,
) -> None:
    now = datetime.now(tz)
    async with session_factory() as session:
        due = await reengagement_service.collect_due(session, now.date(), tz, business.reengagement_stages)
        for item in due:
            user = item.user
            template = await template_service.get_text(session, translator, f"inactive_{item.stage}", user.language)
            balance = await cashback.balance(session, user.id, now)
            text = render(template, name=user.first_name, balance=money(balance))
            await send_to_user(bot, session, user.telegram_id, text, parse_mode=None)
            await notifications.mark_sent(session, reengagement_service.NOTIFICATION_KIND, item.key, now)
            await session.commit()
            await asyncio.sleep(SEND_PAUSE)
    if due:
        logger.info("Qaytish xabarlari yuborildi: %s ta", len(due))


async def payment_reminder_job(
    bot: Bot, session_factory: async_sessionmaker[AsyncSession], translator: Translator, tz: ZoneInfo
) -> None:
    now = datetime.now(tz)
    async with session_factory() as session:
        for admin in await admins.list_all(session):
            key = f"{admin.telegram_id}:{now:%Y-%m}"
            if await notifications.was_sent(session, PAYMENT_KIND, key):
                continue
            template = await template_service.get_text(session, translator, "payment_reminder", admin.language)
            try:
                await bot.send_message(admin.telegram_id, render(template, name=admin.full_name), parse_mode=None)
            except TelegramAPIError as err:
                logger.warning("Adminga %s eslatma yuborilmadi: %s", admin.telegram_id, err)
            await notifications.mark_sent(session, PAYMENT_KIND, key, now)
            await session.commit()


def setup_scheduler(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    translator: Translator,
    tz: ZoneInfo,
    business: BusinessRules,
    api: BillzGateway,
    sync_seconds: int = 120,
    shop_ids: list[str] | None = None,
) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=tz)
    common = {"replace_existing": True, "coalesce": True, "max_instances": 1, "misfire_grace_time": 3600}
    messaging = {"bot": bot, "session_factory": session_factory, "translator": translator, "tz": tz}

    scheduler.add_job(
        billz_sync_job,
        IntervalTrigger(seconds=sync_seconds, timezone=tz),
        kwargs={**messaging, "business": business, "api": api, "shop_ids": shop_ids},
        id="billz_sync",
        **{**common, "misfire_grace_time": sync_seconds},
    )
    scheduler.add_job(
        billz_link_job,
        IntervalTrigger(minutes=10, timezone=tz),
        kwargs={"session_factory": session_factory, "tz": tz, "business": business, "api": api},
        id="billz_link",
        **common,
    )
    scheduler.add_job(
        expire_cashback_job,
        CronTrigger(hour=0, minute=5, timezone=tz),
        kwargs={"session_factory": session_factory, "tz": tz, "api": api},
        id="expire_cashback",
        **common,
    )
    scheduler.add_job(
        reconcile_job,
        CronTrigger(hour=3, minute=0, timezone=tz),
        kwargs={**messaging, "business": business, "api": api},
        id="billz_reconcile",
        **common,
    )
    scheduler.add_job(
        birthday_job,
        CronTrigger(hour=10, minute=0, timezone=tz),
        kwargs={**messaging, "business": business},
        id="birthday",
        **common,
    )
    scheduler.add_job(
        reengagement_job,
        CronTrigger(hour=20, minute=0, timezone=tz),
        kwargs={**messaging, "business": business},
        id="reengagement",
        **common,
    )
    scheduler.add_job(
        payment_reminder_job,
        CronTrigger(day=25, hour=10, minute=0, timezone=tz),
        kwargs=messaging,
        id="payment_reminder",
        **common,
    )
    return scheduler
