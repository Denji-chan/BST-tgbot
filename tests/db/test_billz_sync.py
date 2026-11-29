"""Billz sinxronizatsiyasi: soxta Billz bilan (cashbackni Billz hisoblaydi)."""

from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("aiosqlite")
pytest.importorskip("pytest_asyncio")

from sqlalchemy import select  # noqa: E402

from services import billz_sync, cashback_service  # noqa: E402
from services.registration_service import register_user  # noqa: E402
from services.rules import BusinessRules  # noqa: E402
from tests.db.billz_fake import FakeGateway  # noqa: E402
from utils.db_api.models import CashbackTransaction as Tx  # noqa: E402
from utils.db_api.models import Referral, User  # noqa: E402
from utils.db_api.repositories import birthdays, cashback, pending, purchases, users  # noqa: E402

TZ = ZoneInfo("Asia/Tashkent")
RULES = BusinessRules()


async def _referral_status(session, friend_id):
    # Ustun so'rovi har doim bazadagi joriy qiymatni qaytaradi (boshqa sessiya o'zgartirgan bo'lsa ham)
    return await session.scalar(select(Referral.status).where(Referral.referred_id == friend_id))


async def _sync(session_factory, billz, now):
    return await billz_sync.sync_orders(session_factory, billz, now, TZ, RULES)


# ---------------------------------------------------------------- bog'lash


async def test_link_existing_client_imports_balance(session, make_user, billz, now):
    user = await make_user()
    billz.add_client("cl-1", user.phone, balance=12_000)
    result = await billz_sync.link_user(session, billz, user, now, TZ, RULES)
    assert result.linked and not result.created
    assert result.opening_balance == 12_000
    assert user.billz_client_id == "cl-1"
    assert await cashback.balance(session, user.id, now) == 12_000
    assert billz.updates == [("cl-1", str(user.telegram_id))]  # chat_id yozildi


async def test_link_creates_new_client(session, make_user, billz, now):
    user = await make_user()
    result = await billz_sync.link_user(session, billz, user, now, TZ, RULES)
    assert result.linked and result.created
    assert user.billz_client_id in billz.clients
    assert await cashback.balance(session, user.id, now) == 0


async def test_read_only_does_not_create_client(session, make_user, now):
    user = await make_user()
    result = await billz_sync.link_user(session, FakeGateway(read_only=True), user, now, TZ, RULES)
    assert not result.linked
    assert user.billz_client_id is None
    assert [u.id for u in await users.unlinked(session)] == [user.id]


# ---------------------------------------------------------------- cheklar


async def test_sale_synced_once_with_billz_cashback(session_factory, session, linked_user, billz, now):
    user = await linked_user(balance=5_000)
    await cashback_service.add_credit(
        session,
        user_id=user.id,
        type_=Tx.TYPE_OPENING,
        amount=5_000,
        now=now - timedelta(days=30),
        tz=TZ,
        business=RULES,
    )
    await session.commit()
    billz.order(user.billz_client_id, "o1", 250_000, now, earned=7_350, spent=5_000)

    report = await _sync(session_factory, billz, now)
    assert (report.processed, report.skipped, report.errors) == (1, 0, 0)
    notice = report.notices[0]
    assert (notice.total, notice.cashback_used, notice.cashback_earned) == (250_000, 5_000, 7_350)
    assert notice.balance == 7_350
    assert await cashback.balance(session, user.id, now) == billz.balances[user.billz_client_id]
    purchase = await purchases.get_by_billz_order_id(session, "o1")
    assert purchase.order_type == "SALE" and purchase.paid == 245_000

    again = await _sync(session_factory, billz, now + timedelta(minutes=2))
    assert again.processed == 0 and again.notices == []


async def test_cashback_taken_from_billz_balance_when_order_field_empty(
    session_factory, session, linked_user, billz, now
):
    """Billz chekda cashbackni boshqa maydonda bersa ham, balans oshgani bo'yicha to'g'ri summa yoziladi."""
    user = await linked_user()
    billz.order(user.billz_client_id, "z1", 125_000, now, earned=0)
    billz.balances[user.billz_client_id] += 3_750  # Billz cashbackni qo'shgan
    report = await _sync(session_factory, billz, now)
    notice = report.notices[0]
    assert notice.cashback_earned == 3_750 and notice.balance == 3_750
    purchase = await purchases.get_by_billz_order_id(session, "z1")
    assert purchase.cashback_earned == 3_750


async def test_refresh_balance_on_profile(session, linked_user, make_user, billz, now):
    """Billz cashback qo'shgan, chek hali hisobotda yo'q: profil ochilganda balans darhol to'g'ri."""
    user = await linked_user()
    billz.balances[user.billz_client_id] = 12_900
    await billz_sync.refresh_balance(session, billz, user, now, TZ, RULES)
    assert await cashback.balance(session, user.id, now) == 12_900
    await billz_sync.refresh_balance(session, billz, user, now, TZ, RULES)  # ikkinchi marta o'zgarmaydi
    assert await cashback.balance(session, user.id, now) == 12_900

    unlinked = await make_user()
    billz.add_client("cl-profile", unlinked.phone, balance=4_000)
    await billz_sync.refresh_balance(session, billz, unlinked, now, TZ, RULES)
    assert unlinked.billz_client_id == "cl-profile"
    assert await cashback.balance(session, unlinked.id, now) == 4_000


@pytest.fixture(autouse=True)
def _reset_sync_memory():
    billz_sync._announced_orders.clear()
    billz_sync._link_attempted.clear()


async def test_orders_of_unknown_customers_and_before_registration(session_factory, linked_user, billz, now):
    user = await linked_user(linked_at=now)  # ro'yxatdan o'tgan vaqt: now
    billz.order("someone-else", "x1", 100_000, now, earned=3_000)
    billz.order(user.billz_client_id, "x2", 100_000, now - timedelta(minutes=5), earned=3_000)  # botdan oldin
    billz.order("", "x3", 50_000, now)  # mijoz biriktirilmagan
    report = await _sync(session_factory, billz, now + timedelta(minutes=1))
    assert (report.processed, report.skipped, report.unknown) == (0, 2, 1)
    assert report.notices == []


async def test_unknown_customer_order_processed_after_linking(session_factory, session, make_user, billz, now):
    """Mijoz botda bor, lekin Billz'da yo'q edi: kassir uni xarid paytida yaratdi (raqam '+' siz)."""
    user = await make_user(registered_at=now - timedelta(hours=1))
    billz.add_client("cl-new", user.phone.lstrip("+"))
    billz.order("cl-new", "n1", 200_000, now - timedelta(minutes=1), earned=6_000)

    report = await _sync(session_factory, billz, now)
    assert report.processed == 1
    notice = report.notices[0]
    assert notice.cashback_earned == 6_000 and notice.balance == 6_000
    # Cashback bog'lanishdagi "opening" partiyasida: ikki marta qo'shilmaydi
    assert await cashback.balance(session, user.id, now) == 6_000
    again = await _sync(session_factory, billz, now + timedelta(minutes=2))
    assert again.processed == 0 and again.notices == []


async def test_order_of_customer_linked_later_waits(session_factory, session, make_user, now):
    """READ_ONLY: mijoz Billz'da yo'q. Chek belgilanmaydi va mijoz bog'langach qayta ishlanadi."""
    gateway = FakeGateway(read_only=True)
    user = await make_user(registered_at=now - timedelta(hours=1))
    gateway.order("cl-late", "l1", 100_000, now - timedelta(minutes=1), earned=3_000)
    first = await _sync(session_factory, gateway, now)
    assert first.unknown == 1 and first.processed == 0

    gateway.add_client("cl-late", user.phone)  # kassir mijozni Billz'da yaratdi
    gateway.balances["cl-late"] = 3_000
    assert await billz_sync.link_unlinked(session_factory, gateway, now + timedelta(minutes=5), TZ, RULES) == 1
    second = await _sync(session_factory, gateway, now + timedelta(minutes=6))
    assert second.processed == 1
    assert await cashback.balance(session, user.id, now + timedelta(minutes=6)) == 3_000


async def test_birthday_discount_marked(session_factory, session, linked_user, billz, now):
    today = now.astimezone(TZ).date()
    user = await linked_user(birth_date=date(2004, today.month, today.day))
    billz.order(user.billz_client_id, "b1", 360_000, now, earned=10_800, discount=10)
    await _sync(session_factory, billz, now)
    assert await birthdays.is_used(session, user.id, today.year)


async def test_sale_updates_last_purchase(session_factory, session, linked_user, billz, now):
    user = await linked_user()
    billz.order(user.billz_client_id, "s1", 100_000, now - timedelta(hours=1), earned=3_000)
    await _sync(session_factory, billz, now)
    last = await session.scalar(select(User.last_purchase_at).where(User.id == user.id))
    assert last == now - timedelta(hours=1)


# ---------------------------------------------------------------- referal


async def _friend(session, billz, referrer, now, n=1):
    result = await register_user(
        session,
        telegram_id=7000 + n,
        first_name="Do'st",
        last_name="Test",
        phone=f"+99899000{n:04d}",
        birth_date=date(2005, 1, 1),
        language="uz",
        referrer_id=referrer.id,
        now=now - timedelta(days=1),
    )
    friend = result.user
    friend.billz_client_id = f"fr-{n}"
    friend.billz_linked_at = now - timedelta(days=1)
    billz.add_client(f"fr-{n}", friend.phone)
    await session.commit()
    return friend


async def test_referral_bonus_given_and_pushed_to_billz(session_factory, session, linked_user, billz, now):
    referrer = await linked_user(balance=1_000)
    friend = await _friend(session, billz, referrer, now)
    billz.order(friend.billz_client_id, "f1", 320_000, now, earned=9_600)

    report = await _sync(session_factory, billz, now)
    assert len(report.rewards) == 1 and report.rewards[0].amount == 30_000
    assert await _referral_status(session, friend.id) == "rewarded"
    assert await pending.all_pending(session) == {referrer.id: 30_000}

    await billz_sync.push_pending(session_factory, billz)
    assert billz.balances[referrer.billz_client_id] == 31_000
    assert await pending.all_pending(session) == {}


async def test_small_first_sale_closes_referral(session_factory, session, linked_user, billz, now):
    referrer = await linked_user()
    friend = await _friend(session, billz, referrer, now)
    billz.order(friend.billz_client_id, "f1", 280_000, now, earned=8_400)
    billz.order(friend.billz_client_id, "f2", 500_000, now + timedelta(minutes=1), earned=15_000)
    report = await _sync(session_factory, billz, now + timedelta(minutes=2))
    assert report.rewards == []
    assert await _referral_status(session, friend.id) == "rejected"


async def test_return_below_threshold_reverses_bonus(session_factory, session, linked_user, billz, now):
    referrer = await linked_user()
    friend = await _friend(session, billz, referrer, now)
    billz.order(friend.billz_client_id, "f1", 320_000, now, earned=9_600)
    await _sync(session_factory, billz, now)
    await billz_sync.push_pending(session_factory, billz)
    assert billz.balances[referrer.billz_client_id] == 30_000

    billz.order(
        friend.billz_client_id, "r1", 100_000, now + timedelta(hours=1), spent=3_000, order_type="RETURN", parent="f1"
    )
    await _sync(session_factory, billz, now + timedelta(hours=1, minutes=1))
    assert await _referral_status(session, friend.id) == "reversed"
    await billz_sync.push_pending(session_factory, billz)
    assert billz.balances[referrer.billz_client_id] == 0
    assert await cashback.balance(session, referrer.id, now + timedelta(hours=2)) == 0


# ---------------------------------------------------------------- kuyish va solishtirish


async def test_expire_and_push(session_factory, session, linked_user, billz, now):
    user = await linked_user(balance=3_000)
    await cashback_service.add_credit(
        session, user_id=user.id, type_=Tx.TYPE_EARN, amount=3_000, now=now - timedelta(days=95), tz=TZ, business=RULES
    )
    await session.commit()
    burned = await billz_sync.expire_and_push(session_factory, billz, now)
    assert burned == {user.id: 3_000}
    assert billz.balances[user.billz_client_id] == 0
    assert await pending.all_pending(session) == {}


async def test_read_only_keeps_pending(session_factory, session, linked_user, now):
    ro = FakeGateway(read_only=True)
    user = await linked_user()
    await pending.add(session, user.id, 30_000)
    await session.commit()
    assert await billz_sync.push_pending(session_factory, ro) == 0
    assert await pending.all_pending(session) == {user.id: 30_000}


async def test_reconcile_fixes_both_directions(session_factory, session, linked_user, billz, now):
    more = await linked_user(balance=5_000)
    less = await linked_user(balance=0)
    await cashback_service.add_credit(
        session, user_id=more.id, type_=Tx.TYPE_EARN, amount=2_000, now=now, tz=TZ, business=RULES
    )
    await cashback_service.add_credit(
        session, user_id=less.id, type_=Tx.TYPE_EARN, amount=1_000, now=now, tz=TZ, business=RULES
    )
    await session.commit()
    report = await billz_sync.reconcile(session_factory, billz, now, TZ, RULES)
    assert (report.checked, report.fixed, report.plus, report.minus) == (2, 2, 3_000, 1_000)
    assert await cashback.balance(session, more.id, now) == 5_000
    assert await cashback.balance(session, less.id, now) == 0
