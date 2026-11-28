"""Billz tokenlarini bazada saqlash (bot qayta ishga tushsa ham bir martalik refresh token yo'qolmaydi)."""

import json
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from utils.billz_api.schemas import Tokens
from utils.db_api.repositories import state

KEY = "billz_tokens"


class DbTokenStore:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def load(self) -> Tokens | None:
        async with self._factory() as session:
            raw = await state.get(session, KEY)
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return Tokens(
                access_token=data["access_token"],
                refresh_token=data.get("refresh_token", ""),
                expires_at=datetime.fromisoformat(data["expires_at"]),
            )
        except (ValueError, KeyError):
            return None

    async def save(self, tokens: Tokens | None) -> None:
        async with self._factory() as session:
            if tokens is None:
                await state.delete(session, KEY)
            else:
                value = json.dumps(
                    {
                        "access_token": tokens.access_token,
                        "refresh_token": tokens.refresh_token,
                        "expires_at": tokens.expires_at.isoformat(),
                    }
                )
                await state.set_value(session, KEY, value)
            await session.commit()
