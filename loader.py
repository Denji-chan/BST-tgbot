from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from data import config
from data.config import settings
from utils.billz_api.client import BillzApi, aiohttp_transport
from utils.billz_api.token_store import DbTokenStore
from utils.db_api.base import create_engine, create_session_factory
from utils.misc.i18n import i18n

bot = Bot(
    token=config.BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

engine = create_engine(config.DATABASE_URL)
session_factory = create_session_factory(engine)

billz_transport, close_billz = aiohttp_transport()
billz = BillzApi(
    secret_token=settings.billz_secret_token,
    base_url=settings.billz_base_url,
    tz=settings.timezone,
    transport=billz_transport,
    token_store=DbTokenStore(session_factory),
    read_only=settings.billz_read_only,
)
billz_shop_ids = [settings.billz_shop_id] if settings.billz_shop_id else None

__all__ = ["bot", "dp", "storage", "engine", "session_factory", "i18n", "billz", "close_billz", "billz_shop_ids"]
