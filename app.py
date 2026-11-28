"""Botni ishga tushirish nuqtasi.

aiogram 2 shablonidagi `executor.start_polling` o'rniga aiogram 3 uslubi:
`asyncio.run(main())` va `dp.start_polling(bot)`.
"""

import asyncio
import logging
import os
from pathlib import Path

# bestshop.db va logs har doim loyiha papkasida bo'lsin, qayerdan ishga tushirilmasin
os.chdir(Path(__file__).resolve().parent)

from aiogram import Bot  # noqa: E402

from data.config import DEVELOPER_ID, RULES, TIMEZONE, settings  # noqa: E402
from handlers import setup_routers  # noqa: E402
from loader import billz, billz_shop_ids, bot, close_billz, dp, engine, i18n, session_factory  # noqa: E402
from middlewares import setup_middlewares  # noqa: E402
from utils.db_api.migrate import upgrade_database  # noqa: E402
from utils.db_api.repositories import admins  # noqa: E402
from utils.misc.logging import setup_logging  # noqa: E402
from utils.notify_admins import on_startup_notify  # noqa: E402
from utils.scheduler import setup_scheduler  # noqa: E402
from utils.set_bot_commands import set_default_commands  # noqa: E402

scheduler = setup_scheduler(
    bot,
    session_factory,
    i18n,
    TIMEZONE,
    RULES,
    billz,
    sync_seconds=settings.billz_sync_seconds,
    shop_ids=billz_shop_ids,
)


async def on_startup(bot: Bot) -> None:
    # Developer adminlar jadvalida ham bo'lishi kerak (uning tilini saqlash uchun).
    async with session_factory() as session:
        await admins.ensure(session, DEVELOPER_ID, "Developer")
        await session.commit()

    me = await bot.get_me()
    dp["bot_username"] = me.username
    await set_default_commands(bot, i18n)
    await on_startup_notify(bot, i18n)
    if settings.billz_read_only:
        logging.warning("Billz READ_ONLY rejimi yoqilgan: Billz'ga hech narsa yozilmaydi (.env: BILLZ_READ_ONLY)")
    scheduler.start()
    logging.info("Scheduler ishga tushdi: %s ta vazifa", len(scheduler.get_jobs()))


async def on_shutdown() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
    await close_billz()
    await engine.dispose()


async def main() -> None:
    setup_logging(
        level=settings.log_level,
        log_dir=settings.log_dir,
        tz=settings.timezone,
        secrets=[settings.bot_token, settings.billz_secret_token],
    )

    dp["session_factory"] = session_factory
    dp["billz"] = billz
    setup_middlewares(dp, session_factory, i18n)
    dp.include_router(setup_routers())
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    # Bot o'chiq turgan paytda yig'ilib qolgan eski xabarlarga javob bermaymiz.
    await bot.delete_webhook(drop_pending_updates=True)
    logging.info("Bot polling rejimida ishga tushmoqda")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    # Jadvallar yo'q bo'lsa yaratiladi, yangi migratsiyalar qo'llanadi
    upgrade_database(settings.database_url)
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Bot to'xtatildi")
