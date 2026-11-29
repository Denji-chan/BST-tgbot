"""Billz bilan sinxronizatsiya.

1. link_user         - ro'yxatdan o'tgan mijozni Billz'dagi mijozga bog'laydi (telefon bo'yicha) yoki yaratadi.
2. sync_orders       - Billz'dagi yangi cheklarni oladi: xarid, ishlatilgan va qo'shilgan cashback,
                       referal bonusi, tug'ilgan kun chegirmasi belgisi. Har bir chek bir marta.
3. push_pending      - bot o'zi qilgan o'zgarishlarni (referal bonusi, kuyish) Billz balansiga yuboradi.
4. expire_and_push   - 90 kun o'tgan cashbackni kuydiradi va Billz'dan ayiradi.
5. reconcile         - Billz balansi bilan bot ledger'ini solishtiradi va farqni tuzatadi (Billz - asosiy manba).

Bu modul aiogram'ga bog'liq emas: xabarlar ro'yxat ko'rinishida qaytariladi, ularni scheduler yuboradi.
"""

import logging
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from services import birthday as birthday_rules
from services import cashback as cashback_rules
from services import cashback_service, referral_service
from services.rules import BusinessRules
from utils.billz_api.errors import BillzAuthError, BillzError
from utils.billz_api.schemas import BillzClient, OrderDetail, TransactionRow
from utils.db_api.models import BillzOrder, Purchase, User
from utils.db_api.models import CashbackTransaction as Tx
from utils.db_api.repositories import billz_orders, birthdays, cashback, pending, purchases, state, users
from utils.db_api.repositories.purchases import ItemData

logger = logging.getLogger(__name__)

SYNC_DATE_KEY = "billz_sync_date"
# Bot ishlab turgan paytda logga bir marta yoziladigan cheklar va bog'lashga urinilgan Billz mijozlari
_announced_orders: set[str] = set()
_link_attempted: set[str] = set()
PAGE_LIMIT = 100
MAX_PAGES = 50


class BillzGateway(Protocol):
    read_only: bool

    async def find_client_by_phone(self, phone: str) -> BillzClient | None: ...

    async def create_client(
        self, *, phone: str, first_name: str, last_name: str, birth_date: date, chat_id: str
    ) -> str | None: ...

    async def update_client(self, client: BillzClient, *, chat_id: str, birth_date: date | None) -> bool: ...

    async def get_customer_balance(self, client_id: str) -> int: ...

    async def transactions(
        self, start: date, end: date, *, page: int = 1, limit: int = 100, shop_ids: list[str] | None = None
    ) -> tuple[int, list[TransactionRow]]: ...

    async def get_order(self, order_id: str) -> OrderDetail: ...

    async def add_to_balance(self, client_id: str, delta: int) -> int | None: ...


# ---------------------------------------------------------------- mijozni bog'lash


@dataclass(frozen=True)
class LinkResult:
    linked: bool
    created: bool = False
    opening_balance: int = 0
    reason: str = ""


async def link_user(
    session: AsyncSession, api: BillzGateway, user: User, now: datetime, tz: ZoneInfo, business: BusinessRules
) -> LinkResult:
    """Mijozni Billz'ga bog'laydi va commit qiladi. Billz'da bor bo'lgan balans "opening" partiyasi bo'ladi."""
    if user.billz_client_id:
        return LinkResult(linked=True, reason="already")

    client = await api.find_client_by_phone(user.phone)
    created = False
    if client is not None:
        client_id = client.id
        if client.chat_id != str(user.telegram_id) or client.birth_date is None:
            await api.update_client(client, chat_id=str(user.telegram_id), birth_date=user.birth_date)
        opening = client.balance
    else:
        client_id = await api.create_client(
            phone=user.phone,
            first_name=user.first_name,
            last_name=user.last_name,
            birth_date=user.birth_date,
            chat_id=str(user.telegram_id),
        )
        if client_id is None:  # READ_ONLY rejimi: Billz'da mijoz yaratilmadi
            return LinkResult(linked=False, reason="read_only")
        created = True
        opening = 0

    other = await users.get_by_billz_client_id(session, client_id)
    if other is not None and other.id != user.id:
        logger.warning("Billz mijozi %s allaqachon boshqa foydalanuvchiga (%s) bog'langan", client_id, other.id)
        return LinkResult(linked=False, reason="taken")

    user.billz_client_id = client_id
    user.billz_linked_at = now
    await cashback_service.add_credit(
        session, user_id=user.id, type_=Tx.TYPE_OPENING, amount=opening, now=now, tz=tz, business=business
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return LinkResult(linked=False, reason="taken")
    how = "Billz'da yaratildi" if created else "Billz'da topildi"
    logger.info("Billz: mijoz %s bog'landi (%s), boshlang'ich balans %s so'm", user.id, how, opening)
    return LinkResult(linked=True, created=created, opening_balance=max(0, opening))


async def link_unlinked(
    session_factory: async_sessionmaker[AsyncSession],
    api: BillzGateway,
    now: datetime,
    tz: ZoneInfo,
    business: BusinessRules,
    limit: int = 30,
) -> int:
    """Billz ishlamay qolgan paytda ro'yxatdan o'tganlarni qayta bog'lashga urinadi."""
    count = 0
    async with session_factory() as session:
        user_ids = [u.id for u in await users.unlinked(session, limit)]
        for user_id in user_ids:
            # Har safar qayta yuklaymiz: oldingi xatodagi rollback obyektlarni eskirtiradi
            user = await users.get_by_id(session, user_id)
            if user is None or user.billz_client_id:
                continue
            try:
                result = await link_user(session, api, user, now, tz, business)
            except BillzAuthError:
                raise
            except BillzError as err:
                logger.warning("Billz: mijoz %s bog'lanmadi: %s", user_id, err)
                await session.rollback()
                continue
            count += int(result.linked)
    return count


# ---------------------------------------------------------------- cheklar


@dataclass(frozen=True)
class PurchaseNotice:
    """Mijozga yuboriladigan chek ma'lumoti (ORM obyektlari emas, oddiy qiymatlar)."""

    user_id: int
    telegram_id: int
    language: str
    order_type: str
    total: int
    cashback_used: int
    cashback_earned: int
    paid: int
    items: list[ItemData]
    balance: int


@dataclass(frozen=True)
class RewardNotice:
    referrer_id: int
    referrer_telegram_id: int
    referrer_language: str
    friend_name: str
    amount: int
    balance: int


@dataclass
class SyncReport:
    rows: int = 0
    processed: int = 0
    skipped: int = 0
    unknown: int = 0  # mijozi botda yo'q (belgilanmaydi, keyingi safar qayta tekshiriladi)
    errors: int = 0
    notices: list[PurchaseNotice] = field(default_factory=list)
    rewards: list[RewardNotice] = field(default_factory=list)


async def _fetch_rows(api: BillzGateway, start: date, end: date, shop_ids: list[str] | None) -> list[TransactionRow]:
    rows: list[TransactionRow] = []
    for page in range(1, MAX_PAGES + 1):
        count, chunk = await api.transactions(start, end, page=page, limit=PAGE_LIMIT, shop_ids=shop_ids)
        rows.extend(chunk)
        if len(chunk) < PAGE_LIMIT or (count and len(rows) >= count):
            break
    return rows


async def _process_order(
    session: AsyncSession,
    api: BillzGateway,
    user: User,
    row: TransactionRow,
    now: datetime,
    tz: ZoneInfo,
    business: BusinessRules,
    report: SyncReport,
) -> bool:
    """Chekni yozadi va mijozga xabar tayyorlaydi. Botda ro'yxatdan o'tishdan oldingi chek o'tkazib yuboriladi (False).

    Ro'yxatdan o'tgandan keyin, lekin Billz'ga bog'lanishdan oldin bo'lgan chek (masalan, kassir mijozni
    Billz'da xarid paytida yaratgan) yoziladi va mijozga xabar boradi, lekin ledger'ga tegilmaydi:
    uning cashbacki bog'lanishdagi "opening" partiyasida allaqachon bor.
    """
    order = await api.get_order(row.order_id)
    order_type = order.order_type or row.order_type
    sold_at = order.created_at or now
    if sold_at < user.registered_at:
        await billz_orders.mark(session, row.order_id, BillzOrder.STATUS_SKIPPED, user.id, now)
        await session.commit()
        return False
    apply_ledger = user.billz_linked_at is None or sold_at >= user.billz_linked_at
    is_return = order_type == Purchase.TYPE_RETURN
    items = [ItemData(name=i.name, quantity=i.quantity, price=i.price, amount=i.amount) for i in order.items]

    purchase = await purchases.create(
        session,
        user_id=user.id,
        billz_order_id=row.order_id,
        billz_parent_order_id=order.parent_id or None,
        order_number=row.external_id,
        order_type=order_type,
        total=order.total or row.total,
        discount_percent=row.discount_percent,
        cashback_used=order.cashback_spent,
        cashback_earned=order.cashback_earned,
        paid=order.paid,
        items=items,
        created_at=sold_at,
        synced_at=now,
    )

    if apply_ledger:
        # Billz yechgan va qo'shgan cashbackni ledger'ga yozamiz (Billz'ga hech narsa yuborilmaydi)
        debit_type = Tx.TYPE_RETURN_REVERSAL if is_return else Tx.TYPE_SPEND
        credit_type = Tx.TYPE_RETURN_REFUND if is_return else Tx.TYPE_EARN
        taken = await cashback_service.debit_available(
            session, user_id=user.id, type_=debit_type, amount=order.cashback_spent, now=now, purchase_id=purchase.id
        )
        if taken < order.cashback_spent:
            logger.info(
                "Billz chek %s: %s yechildi, botda %s bor edi (farqni tungi solishtirish tuzatadi)",
                row.order_id,
                order.cashback_spent,
                taken,
            )
        await cashback_service.add_credit(
            session,
            user_id=user.id,
            type_=credit_type,
            amount=order.cashback_earned,
            now=now,
            tz=tz,
            business=business,
            purchase_id=purchase.id,
        )

    if order_type == Purchase.TYPE_SALE:
        if user.last_purchase_at is None or sold_at > user.last_purchase_at:
            user.last_purchase_at = sold_at
        # Kassir Billz'da tug'ilgan kun chegirmasini bergan bo'lsa, bu yil uchun belgilaymiz
        if row.discount_percent >= business.birthday_discount_percent:
            year = birthday_rules.discount_year(
                user.birth_date, sold_at.astimezone(tz).date(), business.birthday_extra_days
            )
            if year is not None and not await birthdays.is_used(session, user.id, year):
                await birthdays.add(session, user.id, year, purchase.id, now)
        reward = await referral_service.process_sale(
            session, friend=user, purchase=purchase, now=now, tz=tz, business=business
        )
    else:
        reward = None
    if is_return and order.parent_id:
        await referral_service.process_return(
            session, friend=user, parent_order_id=order.parent_id, now=now, business=business
        )

    await _align_with_billz(session, api, user, purchase, order_type, apply_ledger, now, tz, business)

    await billz_orders.mark(session, row.order_id, BillzOrder.STATUS_PROCESSED, user.id, now)
    notice = PurchaseNotice(
        user_id=user.id,
        telegram_id=user.telegram_id,
        language=user.language,
        order_type=order_type,
        total=purchase.total,
        cashback_used=purchase.cashback_used,
        cashback_earned=purchase.cashback_earned,
        paid=purchase.paid,
        items=items,
        balance=0,
    )
    reward_data = (
        (reward.referrer.id, reward.referrer.telegram_id, reward.referrer.language, user.first_name, reward.amount)
        if reward is not None
        else None
    )
    await session.commit()

    balance = await cashback.balance(session, notice.user_id, now)
    report.notices.append(replace(notice, balance=balance))
    if reward_data is not None:
        referrer_id, tg_id, lang, friend_name, amount = reward_data
        report.rewards.append(
            RewardNotice(
                referrer_id=referrer_id,
                referrer_telegram_id=tg_id,
                referrer_language=lang,
                friend_name=friend_name,
                amount=amount,
                balance=await cashback.balance(session, referrer_id, now),
            )
        )
    return True


async def _align_with_billz(
    session: AsyncSession,
    api: BillzGateway,
    user: User,
    purchase: Purchase | None,
    order_type: str,
    apply_ledger: bool,
    now: datetime,
    tz: ZoneInfo,
    business: BusinessRules,
) -> int:
    """Chekdan keyin bot balansini Billz'dagi haqiqiy balansga tenglashtiradi.

    Billz chekda qo'shilgan cashbackni biz kutgan maydonda bermasa ham, mijozga to'g'ri summa
    va to'g'ri balans boradi: sotuvda chek "0" desa-yu, Billz balansi oshgan bo'lsa, farq shu chekning
    cashbacki deb yoziladi. Boshqa farqlar tungi solishtirishdagidek tuzatiladi.
    """
    if not user.billz_client_id:
        return 0
    try:
        billz_balance = await api.get_customer_balance(user.billz_client_id)
    except BillzAuthError:
        raise
    except BillzError as err:
        logger.info("Billz: mijoz %s balansi o'qilmadi, tungi solishtirish tuzatadi: %s", user.id, err)
        return 0
    if (await pending.all_pending(session)).get(user.id):
        return 0  # bot o'zgarishi Billz'ga hali yuborilmagan: farq kutilgan
    diff = billz_balance - await cashback.balance(session, user.id, now)
    if (
        diff > 0
        and purchase is not None
        and apply_ledger
        and order_type == Purchase.TYPE_SALE
        and purchase.cashback_earned == 0
    ):
        await cashback_service.add_credit(
            session,
            user_id=user.id,
            type_=Tx.TYPE_EARN,
            amount=diff,
            now=now,
            tz=tz,
            business=business,
            purchase_id=purchase.id,
        )
        purchase.cashback_earned = diff
        logger.info("Billz chek %s: cashback summasi Billz balansidan olindi: %s", purchase.billz_order_id, diff)
    elif diff > 0:
        await cashback_service.add_credit(
            session, user_id=user.id, type_=Tx.TYPE_SYNC_PLUS, amount=diff, now=now, tz=tz, business=business
        )
    elif diff < 0:
        await cashback_service.debit_available(
            session, user_id=user.id, type_=Tx.TYPE_SYNC_MINUS, amount=-diff, now=now
        )
    return diff


async def refresh_balance(
    session: AsyncSession, api: BillzGateway, user: User, now: datetime, tz: ZoneInfo, business: BusinessRules
) -> None:
    """Mijoz profilni ochganda: hali bog'lanmagan bo'lsa bog'laydi, balansni Billz bilan tenglashtiradi.

    Xarid cheki hisobotga biroz kechikib tushsa ham, mijoz Billz bergan cashbackni darhol ko'radi.
    """
    if not user.billz_client_id:
        await link_user(session, api, user, now, tz, business)
        if not user.billz_client_id:
            return
    diff = await _align_with_billz(session, api, user, None, "", False, now, tz, business)
    if diff:
        logger.info("Billz: mijoz %s balansi profil ochilganda tuzatildi: %+d", user.id, diff)
        await session.commit()


async def sync_orders(
    session_factory: async_sessionmaker[AsyncSession],
    api: BillzGateway,
    now: datetime,
    tz: ZoneInfo,
    business: BusinessRules,
    shop_ids: list[str] | None = None,
) -> SyncReport:
    """Oxirgi sinxronizatsiya sanasidan bugungacha bo'lgan yangi cheklarni qayta ishlaydi."""
    report = SyncReport()
    today = now.astimezone(tz).date()
    async with session_factory() as session:
        saved = await state.get(session, SYNC_DATE_KEY)
    start = min(date.fromisoformat(saved), today) if saved else today

    rows = await _fetch_rows(api, start, today, shop_ids)
    report.rows = len(rows)
    async with session_factory() as session:
        seen = await billz_orders.seen_ids(session, [r.order_id for r in rows])
    new_rows = [r for r in rows if r.order_id not in seen]
    customer_ids = sorted({r.customer_id for r in new_rows if r.customer_id})

    # Chekdagi mijoz botda hali bog'lanmagan bo'lsa (masalan, kassir uni hozirgina Billz'da yaratgan),
    # ro'yxatdan o'tgan, lekin bog'lanmagan mijozlarni darhol bog'lashga urinamiz.
    async with session_factory() as session:
        owners = await users.by_billz_client_ids(session, customer_ids)
    fresh_unknown = [cid for cid in customer_ids if cid not in owners and cid not in _link_attempted]
    if fresh_unknown:
        _link_attempted.update(fresh_unknown)
        linked = await link_unlinked(session_factory, api, now, tz, business)
        if linked:
            logger.info("Billz: yangi chek sabab %s ta mijoz bog'landi", linked)

    async with session_factory() as session:
        owners = await users.by_billz_client_ids(session, customer_ids)
        for row in new_rows:
            if not row.customer_id:
                _announce(row, "chekka mijoz biriktirilmagan, cashback hisoblanmaydi")
                await billz_orders.mark(session, row.order_id, BillzOrder.STATUS_SKIPPED, None, now)
                await session.commit()
                report.skipped += 1
                continue
            user = owners.get(row.customer_id)
            if user is None:
                # Belgilamaymiz: mijoz shu kun ichida botga bog'lansa, chek keyingi safar qayta ishlanadi
                _announce(row, "bu mijoz botda ro'yxatdan o'tmagan yoki Billz'ga bog'lanmagan")
                report.unknown += 1
                continue
            try:
                if await _process_order(session, api, user, row, now, tz, business, report):
                    report.processed += 1
                else:
                    report.skipped += 1
            except BillzAuthError:
                await session.rollback()
                raise
            except Exception:
                # Chek belgilanmaydi va keyingi safar qayta uriniladi
                logger.exception("Billz chek %s qayta ishlanmadi", row.order_id)
                await session.rollback()
                report.errors += 1
                owners = await users.by_billz_client_ids(session, customer_ids)

        if report.errors == 0:
            await state.set_value(session, SYNC_DATE_KEY, today.isoformat(), now)
            await session.commit()
    if report.processed:
        logger.info("Billz: %s ta yangi chek qayta ishlandi va mijozlarga xabar yuborildi", report.processed)
    return report


def _announce(row: TransactionRow, reason: str) -> None:
    """Bot ishlab turgan paytda har bir chek haqida logga faqat bir marta yozadi."""
    if row.order_id in _announced_orders:
        return
    _announced_orders.add(row.order_id)
    number = row.external_id or row.order_id
    logger.info("Billz chek %s (%s so'm): %s", number, row.total, reason)


# ---------------------------------------------------------------- Billz balansiga yuborish


async def push_pending(session_factory: async_sessionmaker[AsyncSession], api: BillzGateway) -> int:
    """Bot o'zi qilgan o'zgarishlarni Billz'ga yuboradi. Muvaffaqiyatli yuborilganlar sonini qaytaradi."""
    if api.read_only:
        return 0
    sent = 0
    async with session_factory() as session:
        for user_id, delta in (await pending.all_pending(session)).items():
            user = await users.get_by_id(session, user_id)
            if user is None or not user.billz_client_id:
                continue  # bog'langanda yuboriladi
            try:
                result = await api.add_to_balance(user.billz_client_id, delta)
            except BillzAuthError:
                raise
            except BillzError as err:
                logger.warning("Billz: mijoz %s balansiga %s yuborilmadi: %s", user_id, delta, err)
                continue
            if result is not None:
                await pending.clear(session, user_id)
                await session.commit()
                sent += 1
    return sent


async def expire_and_push(
    session_factory: async_sessionmaker[AsyncSession], api: BillzGateway, now: datetime
) -> dict[int, int]:
    """90 kun o'tgan cashbackni kuydiradi va Billz balansidan ayirish uchun navbatga qo'yadi."""
    async with session_factory() as session:
        burned = await cashback_service.expire_due(session, now)
        for user_id, amount in burned.items():
            await pending.add(session, user_id, -amount)
        await session.commit()
    await push_pending(session_factory, api)
    return burned


# ---------------------------------------------------------------- solishtirish


@dataclass
class ReconcileReport:
    checked: int = 0
    fixed: int = 0
    plus: int = 0
    minus: int = 0
    failed: int = 0


async def reconcile(
    session_factory: async_sessionmaker[AsyncSession],
    api: BillzGateway,
    now: datetime,
    tz: ZoneInfo,
    business: BusinessRules,
) -> ReconcileReport:
    """Billz balansi asosiy manba: bot ledger'idagi farqni partiya qo'shish yoki FIFO yechish bilan tuzatadi."""
    report = ReconcileReport()
    async with session_factory() as session:
        waiting = await pending.all_pending(session)
        for user in await users.linked(session):
            if user.id in waiting:
                continue  # Billz'ga hali yuborilmagan o'zgarish bor: keyingi safar
            try:
                billz_balance = await api.get_customer_balance(user.billz_client_id)
            except BillzAuthError:
                raise
            except BillzError as err:
                logger.warning("Billz: mijoz %s balansi o'qilmadi: %s", user.id, err)
                report.failed += 1
                continue
            report.checked += 1
            local = cashback_rules.active_balance(
                [
                    cashback_rules.Lot(id=r.id, remaining=r.remaining, expires_at=r.expires_at)
                    for r in await cashback.active_lots(session, user.id, now)
                ],
                now,
            )
            diff = billz_balance - local
            if diff > 0:
                await cashback_service.add_credit(
                    session, user_id=user.id, type_=Tx.TYPE_SYNC_PLUS, amount=diff, now=now, tz=tz, business=business
                )
                report.plus += diff
            elif diff < 0:
                taken = await cashback_service.debit_available(
                    session, user_id=user.id, type_=Tx.TYPE_SYNC_MINUS, amount=-diff, now=now
                )
                report.minus += taken
            if diff:
                report.fixed += 1
                await session.commit()
    return report
