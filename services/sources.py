"""Mijoz biz haqimizda qayerdan eshitgani (ro'yxatdan o'tishda so'raladi).

Kodlar bazada saqlanadi, ko'rinadigan nomlar locales'da: `source.<kod>`.
Yangi variant qo'shish uchun shu ro'yxatga kod va barcha tillarga `source.<kod>` matnini qo'shing.
"""

SOURCES: tuple[str, ...] = (
    "instagram",
    "telegram",
    "tiktok",
    "facebook",
    "youtube",
    "friend",
    "store",
    "other",
)
UNKNOWN = "unknown"  # savol qo'shilishidan oldin ro'yxatdan o'tganlar


def is_valid(code: str) -> bool:
    return code in SOURCES


def label_key(code: str | None) -> str:
    return f"source.{code if code in SOURCES else UNKNOWN}"
