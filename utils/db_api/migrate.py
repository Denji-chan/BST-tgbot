"""Bazani ishga tushishda avtomatik yangilash (alembic upgrade head).

Shunda botni `python app.py` bilan yoqish kifoya: jadvallar yo'q bo'lsa, yaratiladi,
yangi migratsiya bo'lsa, qo'llanadi. Qo'lda `alembic upgrade head` ham avvalgidek ishlaydi.
"""

from pathlib import Path

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[2]


def upgrade_database(database_url: str) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.attributes["database_url"] = database_url
    # Bot o'z log sozlamasini ishlatadi, alembic.ini dagi logging uni buzmasin
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
