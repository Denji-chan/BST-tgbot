"""Alembic muhiti (async). DATABASE_URL .env dan olinadi, bot tokeni kerak emas."""

import asyncio
from logging.config import fileConfig

from alembic import context
from environs import Env
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from utils.db_api import models  # noqa: F401  (jadvallar metadata'ga yozilishi uchun)
from utils.db_api.base import Base

config = context.config
# Bot ichidan chaqirilganda (utils/db_api/migrate.py) botning log sozlamasi saqlanadi
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

database_url = config.attributes.get("database_url")
if not database_url:
    env = Env()
    env.read_env()
    database_url = env.str("DATABASE_URL", "sqlite+aiosqlite:///bestshop.db")
config.set_main_option("sqlalchemy.url", database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=config.get_main_option("sqlalchemy.url").startswith("sqlite"),
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    # SQLite ustunlarni o'zgartirishni "batch" rejimida qiladi (keyingi migratsiyalar uchun)
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
