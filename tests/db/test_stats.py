from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("aiosqlite")
pytest.importorskip("pytest_asyncio")

from services import billz_sync  # noqa: E402
from services.rules import BusinessRules  # noqa: E402
from services.stats_service import get_stats  # noqa: E402
from utils.db_api.repositories import users  # noqa: E402

TZ = ZoneInfo("Asia/Tashkent")
RULES = BusinessRules()


async def test_stats_by_period(session_factory, session, linked_user, billz, now):
    old_user = await linked_user(registered_at=now - timedelta(days=40), linked_at=now - timedelta(days=40))
    new_user = await linked_user(linked_at=now - timedelta(hours=2))
    billz.order(old_user.billz_client_id, "a", 100_000, now - timedelta(days=20), earned=3_000)
    await billz_sync.sync_orders(session_factory, billz, now - timedelta(days=20), TZ, RULES)
    billz.order(new_user.billz_client_id, "b", 200_000, now, earned=6_000)
    billz.order(old_user.billz_client_id, "c", 10_000, now, earned=150, spent=3_000)
    billz.order(old_user.billz_client_id, "d", 50_000, now, order_type="RETURN", parent="a")
    await billz_sync.sync_orders(session_factory, billz, now, TZ, RULES)

    today = await get_stats(session, "today", now, TZ)
    assert today.customers_total == 2
    assert today.customers_new == 1
    assert today.purchases_count == 2  # vozvrat sotuv hisoblanmaydi
    assert today.purchases_sum == 210_000
    assert today.cashback_given == 6_150
    assert today.cashback_used == 3_000
    assert today.cashback_expired == 0

    month = await get_stats(session, "d30", now, TZ)
    assert month.purchases_count == 3
    assert month.cashback_given == 9_150


async def test_users_list_rows(session_factory, session, linked_user, billz, now):
    user = await linked_user()
    billz.order(user.billz_client_id, "x", 100_000, now, earned=3_000)
    await billz_sync.sync_orders(session_factory, billz, now, TZ, RULES)
    rows = await users.list_page(session, now, 0, 10)
    assert len(rows) == 1
    assert (rows[0].balance, rows[0].purchases_count, rows[0].purchases_sum) == (3_000, 1, 100_000)
    assert len(await users.list_all(session, now)) == 1


async def test_count_by_source(session, make_user, now):
    await make_user(source="instagram")
    await make_user(source="instagram")
    await make_user(source="friend", registered_at=now - timedelta(days=40))
    await make_user()  # savol qo'shilishidan oldin ro'yxatdan o'tgan
    assert await users.count_by_source(session) == {"instagram": 2, "friend": 1, None: 1}
    stats = await get_stats(session, "d30", now, TZ)
    assert stats.sources == {"instagram": 2, None: 1}
