"""Billz API javoblarini o'qish (aiohttp va aiogram'ga bog'liq emas).

Maydon nomlari docs.billz.io/reference/api dagi hujjatdan olingan. Hujjatda ba'zi maydonlarning
ma'nosi aniq yozilmagan (masalan, loyalty_*). Shuning uchun ular shu yerda bir joyda
to'plangan: haqiqiy javob boshqacha bo'lsa, faqat shu faylni tuzatish kifoya.
`scripts/billz_check.py` haqiqiy javoblarni ko'rsatib beradi.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

# Chekdagi cashback maydonlari (order_detail ichida, bo'lmasa yuqori darajada qidiriladi)
FIELD_CASHBACK_EARNED = "loyalty_balance_income"  # Billz shu chekda qo'shgan cashback
FIELD_CASHBACK_SPENT = "loyalty_balance_outcome"  # Billz shu chekda yechgan cashback
FIELD_CASHBACK_PAYMENT = "loyalty_payment"  # cashback bilan to'langan summa (zaxira)
FIELD_NOT_CASHBACK_PAYMENT = "not_loyalty_payment"  # pul bilan to'langan summa

ORDER_TYPES = ("SALE", "RETURN", "EXCHANGE")


def unwrap(body: Any) -> Any:
    """Klassik konvert {code, message, error, data} bo'lsa, data'ni qaytaradi."""
    if isinstance(body, dict) and isinstance(body.get("data"), dict) and ("code" in body or "message" in body):
        return body["data"]
    return body


def to_int(value: Any) -> int:
    """Billz summalari double; so'mga yaxlitlaymiz. None va noto'g'ri qiymat -> 0."""
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return 0


def parse_datetime(value: Any, tz: ZoneInfo) -> datetime | None:
    """ISO yoki 'YYYY-MM-DD HH:MM:SS' satrini timezone'li datetime'ga aylantiradi.

    Vaqt zonasi ko'rsatilmagan bo'lsa, `tz` (Toshkent) deb hisoblanadi.
    """
    if not value or not isinstance(value, str):
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M"):
            try:
                parsed = datetime.strptime(value.strip(), fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed.astimezone(UTC)


def parse_date(value: Any) -> date | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    expires_at: datetime  # UTC


def parse_tokens(body: Any, now: datetime) -> Tokens:
    data = unwrap(body)
    access = (data or {}).get("access_token")
    if not access:
        raise ValueError("Javobda access_token yo'q")
    expires_in = to_int(data.get("expires_in")) or 15 * 24 * 3600
    return Tokens(
        access_token=access,
        refresh_token=data.get("refresh_token") or "",
        expires_at=now.astimezone(UTC) + timedelta(seconds=expires_in),
    )


@dataclass(frozen=True)
class BillzClient:
    id: str
    first_name: str
    last_name: str
    phone_numbers: list[str]
    birth_date: date | None
    gender: str  # "male" | "female" | ""
    chat_id: str
    balance: int


def parse_client(row: dict) -> BillzClient:
    return BillzClient(
        id=str(row.get("id") or ""),
        first_name=row.get("first_name") or "",
        last_name=row.get("last_name") or "",
        phone_numbers=list(row.get("phone_numbers") or []),
        birth_date=parse_date(row.get("birth_date") or row.get("date_of_birth")),
        gender=row.get("gender") or "",
        chat_id=str(row.get("chat_id") or ""),
        balance=to_int(row.get("balance")),
    )


def parse_clients(body: Any) -> tuple[int, list[BillzClient]]:
    data = unwrap(body) or {}
    rows = data.get("clients") or []
    return to_int(data.get("count")), [parse_client(r) for r in rows if r.get("id")]


def gender_code(gender: str) -> int:
    """GET javobidagi "male"/"female" -> POST/PUT uchun 1/2 (0 - belgilanmagan)."""
    return {"male": 1, "female": 2}.get(gender, 0)


@dataclass(frozen=True)
class TransactionRow:
    order_id: str
    external_id: str
    customer_id: str
    order_type: str
    total: int
    discount_percent: int
    shop_id: str
    date: str


def parse_transactions(body: Any) -> tuple[int, list[TransactionRow]]:
    data = unwrap(body) or {}
    rows = []
    for r in data.get("rows") or []:
        if not r.get("order_id"):
            continue
        rows.append(
            TransactionRow(
                order_id=str(r["order_id"]),
                external_id=str(r.get("external_id") or ""),
                customer_id=str(r.get("customer_id") or ""),
                order_type=str(r.get("order_type") or "").upper(),
                total=abs(to_int(r.get("total_price"))),
                discount_percent=to_int(r.get("discount_percent")),
                shop_id=str(r.get("shop_id") or ""),
                date=str(r.get("date") or ""),
            )
        )
    return to_int(data.get("count")), rows


@dataclass(frozen=True)
class OrderItem:
    name: str
    quantity: int
    price: int
    amount: int


@dataclass(frozen=True)
class OrderDetail:
    id: str
    order_type: str
    customer_id: str
    parent_id: str
    created_at: datetime | None  # UTC
    total: int
    cashback_earned: int
    cashback_spent: int
    paid: int
    items: list[OrderItem] = field(default_factory=list)


def _pick(detail: dict, top: dict, name: str) -> Any:
    value = detail.get(name)
    return value if value is not None else top.get(name)


def parse_order(body: Any, tz: ZoneInfo) -> OrderDetail:
    top = unwrap(body) or {}
    detail = top.get("order_detail") or {}

    items = []
    for it in detail.get("order_items") or []:
        product = it.get("product") or {}
        quantity = max(1, abs(to_int(it.get("measurement_value") or 1)))
        amount = abs(to_int(it.get("total_price")))
        price = abs(to_int(it.get("sale_price") or it.get("price") or it.get("retail_price")))
        items.append(
            OrderItem(
                name=str(it.get("name") or product.get("name") or "—"),
                quantity=quantity,
                price=price or (amount // quantity if quantity else amount),
                amount=amount or price * quantity,
            )
        )

    total = abs(to_int(_pick(detail, top, "total_price")))
    spent = abs(to_int(_pick(detail, top, FIELD_CASHBACK_SPENT)))
    if not spent:
        spent = abs(to_int(_pick(detail, top, FIELD_CASHBACK_PAYMENT)))
    earned = abs(to_int(_pick(detail, top, FIELD_CASHBACK_EARNED)))
    not_cashback = _pick(detail, top, FIELD_NOT_CASHBACK_PAYMENT)
    paid = abs(to_int(not_cashback)) if not_cashback is not None else max(0, total - spent)

    created = (
        parse_datetime(top.get("created_at_utc"), UTC)  # type: ignore[arg-type]
        or parse_datetime(top.get("sold_at"), tz)
        or parse_datetime(top.get("finished_at"), tz)
        or parse_datetime(top.get("created_at"), tz)
    )
    return OrderDetail(
        id=str(top.get("id") or ""),
        order_type=str(top.get("order_type") or "").upper(),
        customer_id=str(top.get("customer_id") or ""),
        parent_id=str(top.get("parent_id") or ""),
        created_at=created,
        total=total,
        cashback_earned=earned,
        cashback_spent=spent,
        paid=paid,
        items=items,
    )


@dataclass(frozen=True)
class AsyncResult:
    ok: bool
    status_code: int
    error_code: str
    error_message: str
    correlation_id: str


def parse_async_result(body: Any) -> AsyncResult:
    """Asinxron metodlar (set-balance) javobi. HTTP kanal bilan konvertda status_code va error bo'ladi."""
    body = body if isinstance(body, dict) else {}
    error = body.get("error") or {}
    if not isinstance(error, dict):
        error = {"code": str(error), "message": ""}
    status = to_int(body.get("status_code")) or 200
    code = str(error.get("code") or "")
    return AsyncResult(
        ok=not code and status < 400,
        status_code=status,
        error_code=code,
        error_message=str(error.get("message") or ""),
        correlation_id=str(body.get("correlation_id") or body.get("message") or ""),
    )


def phone_tail(phone: str | None) -> str:
    """Oxirgi 9 raqam: +998 90 123-45-67, 998901234567 va 901234567 bir xil bo'ladi."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    return digits[-9:]


def phone_search_variants(phone: str) -> list[str]:
    """Billz'da raqam qaysi ko'rinishda saqlanganini bilmaymiz: bir necha ko'rinishda qidiramiz."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    variants = [digits, f"+{digits}", digits[-9:]]
    return list(dict.fromkeys(v for v in variants if len(v) >= 9))


def client_has_phone(client: BillzClient, phone: str) -> bool:
    tail = phone_tail(phone)
    return bool(tail) and any(phone_tail(p) == tail for p in client.phone_numbers)
