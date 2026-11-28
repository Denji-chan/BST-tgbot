"""Sozlamalarni tekshirish va yig'ish.

Bu modul hech qanday tashqi kutubxonaga bog'liq emas: u oddiy lug'atdan (os.environ)
o'qiydi. `.env` faylini yuklash `data/config.py` da. Shuning uchun bu yerdagi
tekshiruvlarni alohida testlash mumkin.
"""

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "Asia/Tashkent"
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_LOG_DIR = "logs"
DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///bestshop.db"
DEFAULT_BILLZ_BASE_URL = "https://api-admin.billz.ai"
DEFAULT_BILLZ_SYNC_SECONDS = 120
MIN_BILLZ_SYNC_SECONDS = 60

_TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
_DB_PREFIXES = ("postgresql+asyncpg://", "sqlite+aiosqlite:///")
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_TRUE = {"1", "true", "yes", "ha", "on"}
_FALSE = {"0", "false", "no", "yoq", "yo'q", "off"}


class ConfigError(Exception):
    """Bir yoki bir nechta sozlama noto'g'ri. Xabarda barcha muammolar ro'yxati bo'ladi."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        lines = "\n".join(f"  - {p}" for p in problems)
        super().__init__(f".env sozlamalarida xato:\n{lines}")


@dataclass(frozen=True)
class Settings:
    bot_token: str
    developer_id: int
    database_url: str
    timezone_name: str
    timezone: ZoneInfo
    log_level: int
    log_dir: Path
    billz_secret_token: str = ""
    billz_base_url: str = DEFAULT_BILLZ_BASE_URL
    billz_shop_id: str = ""
    billz_read_only: bool = True
    billz_sync_seconds: int = DEFAULT_BILLZ_SYNC_SECONDS

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


def _get(raw: Mapping[str, str], name: str) -> str:
    return (raw.get(name) or "").strip()


def _bool(raw: Mapping[str, str], name: str, default: bool, problems: list[str]) -> bool:
    value = _get(raw, name).lower()
    if not value:
        return default
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    problems.append(f"{name} true yoki false bo'lishi kerak")
    return default


def build_settings(raw: Mapping[str, str]) -> Settings:
    problems: list[str] = []

    bot_token = _get(raw, "BOT_TOKEN")
    if not bot_token:
        problems.append("BOT_TOKEN bo'sh. @BotFather bergan tokenni yozing")
    elif not _TOKEN_RE.match(bot_token):
        problems.append("BOT_TOKEN formati noto'g'ri (kutilgan ko'rinish: 123456789:AA...)")

    developer_raw = _get(raw, "DEVELOPER_ID")
    developer_id = 0
    if not developer_raw:
        problems.append("DEVELOPER_ID bo'sh. Bosh adminning Telegram ID raqamini yozing")
    else:
        try:
            developer_id = int(developer_raw)
            if developer_id <= 0:
                raise ValueError
        except ValueError:
            problems.append("DEVELOPER_ID musbat butun son bo'lishi kerak")

    database_url = _get(raw, "DATABASE_URL") or DEFAULT_DATABASE_URL
    if not database_url.startswith(_DB_PREFIXES):
        problems.append(f"DATABASE_URL quyidagilardan biri bilan boshlanishi kerak: {', '.join(_DB_PREFIXES)}")

    timezone_name = _get(raw, "TIMEZONE") or DEFAULT_TIMEZONE
    timezone: ZoneInfo | None = None
    try:
        timezone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        problems.append(f"TIMEZONE '{timezone_name}' topilmadi (masalan: {DEFAULT_TIMEZONE})")

    log_level_name = (_get(raw, "LOG_LEVEL") or DEFAULT_LOG_LEVEL).upper()
    if log_level_name not in _LOG_LEVELS:
        problems.append(f"LOG_LEVEL quyidagilardan biri bo'lishi kerak: {', '.join(_LOG_LEVELS)}")

    log_dir = Path(_get(raw, "LOG_DIR") or DEFAULT_LOG_DIR)

    billz_secret_token = _get(raw, "BILLZ_SECRET_TOKEN")
    if not billz_secret_token:
        problems.append("BILLZ_SECRET_TOKEN bo'sh. Billz: Настройки -> Настройки компании -> Ключи интеграции")

    billz_base_url = (_get(raw, "BILLZ_BASE_URL") or DEFAULT_BILLZ_BASE_URL).rstrip("/")
    if not billz_base_url.startswith("https://"):
        problems.append("BILLZ_BASE_URL https:// bilan boshlanishi kerak")

    billz_shop_id = _get(raw, "BILLZ_SHOP_ID")
    if billz_shop_id and not _UUID_RE.match(billz_shop_id):
        problems.append("BILLZ_SHOP_ID UUID ko'rinishida bo'lishi kerak (bo'sh qoldirsa ham bo'ladi)")

    billz_read_only = _bool(raw, "BILLZ_READ_ONLY", True, problems)

    sync_raw = _get(raw, "BILLZ_SYNC_SECONDS") or str(DEFAULT_BILLZ_SYNC_SECONDS)
    billz_sync_seconds = DEFAULT_BILLZ_SYNC_SECONDS
    try:
        billz_sync_seconds = int(sync_raw)
        if billz_sync_seconds < MIN_BILLZ_SYNC_SECONDS:
            raise ValueError
    except ValueError:
        problems.append(f"BILLZ_SYNC_SECONDS kamida {MIN_BILLZ_SYNC_SECONDS} bo'lgan butun son bo'lishi kerak")

    if problems:
        raise ConfigError(problems)

    return Settings(
        bot_token=bot_token,
        developer_id=developer_id,
        database_url=database_url,
        timezone_name=timezone_name,
        timezone=timezone,  # type: ignore[arg-type]
        log_level=getattr(logging, log_level_name),
        log_dir=log_dir,
        billz_secret_token=billz_secret_token,
        billz_base_url=billz_base_url,
        billz_shop_id=billz_shop_id,
        billz_read_only=billz_read_only,
        billz_sync_seconds=billz_sync_seconds,
    )
