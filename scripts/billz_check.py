"""Billz API'ni tekshirish: FAQAT O'QIYDI, Billz'ga hech narsa yozmaydi.

Ishga tushirish (loyiha papkasida):
    python -m scripts.billz_check
    python -m scripts.billz_check --phone 901234567 --days 14
    python -m scripts.billz_check --chek 010102091226

Natija ekranga chiqadi va billz_check_natija.txt fayliga yoziladi. Shu faylni dasturchiga yuboring:
unda kalit va tokenlar yo'q, telefon raqamlarining faqat oxirgi 4 raqami ko'rinadi.

Nimani tekshiradi:
1. Kalit bilan tizimga kirish (403 bo'lsa - kalitga ruxsat yo'q).
2. Do'konlar ro'yxati (BILLZ_SHOP_ID uchun).
3. Oxirgi kunlardagi cheklar va ulardagi mijoz ID'si.
4. Bitta chekning tafsilotlari: cashback maydonlari (loyalty_*) haqiqatda qanday keladi.
5. Chekdagi mijoz ID'si bilan balansni o'qish mumkinmi (client va customer ID bir xilmi).
6. --phone berilsa: mijozni telefon bo'yicha topish.
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from environs import Env  # noqa: E402

from data.settings import ConfigError, build_settings  # noqa: E402
from utils.billz_api import schemas  # noqa: E402
from utils.billz_api.client import BillzApi, MemoryTokenStore, aiohttp_transport  # noqa: E402
from utils.billz_api.errors import BillzAuthError, BillzError  # noqa: E402
from utils.misc.logging import mask_phone_numbers  # noqa: E402
from utils.misc.phone import normalize_phone  # noqa: E402

RESULT_FILE = ROOT / "billz_check_natija.txt"
LOYALTY_KEYS = (
    "with_cashback",
    "returned_cashback",
    "loyalty_balance_income",
    "loyalty_balance_outcome",
    "loyalty_payment",
    "not_loyalty_payment",
    "gift_card_payment",
    "total_price",
)
TOP_KEYS = ("order_type", "order_status", "customer_id", "parent_id", "created_at", "created_at_utc", "sold_at")

lines: list[str] = []


def out(text: str = "") -> None:
    text = mask_phone_numbers(text)
    print(text)
    lines.append(text)


def numeric_fields(data: Any, prefix: str = "", depth: int = 0) -> list[str]:
    """Javobdagi barcha son maydonlari (ism, telefon kabi matnlar chiqarilmaydi)."""
    found: list[str] = []
    if isinstance(data, dict):
        for key, value in sorted(data.items()):
            path = f"{prefix}{key}"
            if isinstance(value, bool):
                found.append(f"{path} = {value}")
            elif isinstance(value, (int, float)):
                found.append(f"{path} = {value}")
            elif isinstance(value, dict) and depth < 2:
                found.extend(numeric_fields(value, f"{path}.", depth + 1))
            elif isinstance(value, list) and value and isinstance(value[0], dict) and depth < 2:
                found.extend(numeric_fields(value[0], f"{path}[0].", depth + 1))
    return found


def short(value: Any, limit: int = 80) -> str:
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "..."


async def run(phone: str | None, days: int, order_number: str | None = None) -> int:
    Env().read_env(str(ROOT / ".env"))
    try:
        settings = build_settings(os.environ)
    except ConfigError as err:
        out(str(err))
        return 1

    transport, close = aiohttp_transport(timeout_seconds=60)
    api = BillzApi(
        settings.billz_secret_token,
        settings.billz_base_url,
        settings.timezone,
        transport,
        token_store=MemoryTokenStore(),
        read_only=True,  # bu skript hech qachon yozmaydi
    )
    problems = 0
    try:
        out("=== 1. Tizimga kirish ===")
        try:
            tokens = await api.login()
            out(f"OK. Token muddati: {tokens.expires_at:%Y-%m-%d %H:%M} UTC")
        except BillzAuthError as err:
            out(f"XATO {err.status}: kalit noto'g'ri yoki faollashtirilmagan. {err.message}")
            return 1

        out("\n=== 2. Do'konlar ===")
        try:
            shops = await api.shops()
            for shop in shops:
                out(f"- {shop.get('name')}  ID: {shop.get('id')}")
            if not shops:
                out("Ro'yxat bo'sh yoki boshqa formatda keldi.")
        except BillzError as err:
            problems += 1
            out(f"XATO {err.status}: {err.message} (do'konlarni ko'rishga ruxsat yo'q bo'lishi mumkin)")

        out(f"\n=== 3. Oxirgi {days} kundagi cheklar ===")
        today = datetime.now(settings.timezone).date()
        shop_ids = [settings.billz_shop_id] if settings.billz_shop_id else None
        rows: list[schemas.TransactionRow] = []
        try:
            count, rows = await api.transactions(today - timedelta(days=days), today, limit=100, shop_ids=shop_ids)
            out(f"Jami: {count}. Birinchi {len(rows)} tasi:")
            for r in rows[:10]:
                cust = "bor" if r.customer_id else "yo'q"
                out(f"- {r.date} | {r.order_type} | {r.total} so'm | chegirma {r.discount_percent}% | mijoz: {cust}")
        except BillzError as err:
            problems += 1
            out(f"XATO {err.status}: {err.message} (hisobotlarga ruxsat kerak)")

        sample = next((r for r in rows if r.customer_id and r.order_type == "SALE"), None) or next(
            (r for r in rows if r.customer_id), None
        )
        if order_number:
            wanted = order_number.lstrip("#")
            sample = next((r for r in rows if wanted in (r.external_id, r.order_id)), None)
            if sample is None:
                out(f"#{wanted} raqamli chek oxirgi {days} kun ichida topilmadi.")
        out("\n=== 4. Chek tafsilotlari (cashback maydonlari) ===")
        if sample is None:
            out("Mijozi bor chek topilmadi. Kassada mijoz tanlangan holda bitta sotuv qiling va qayta ishga tushiring.")
        else:
            try:
                raw = await api.request("GET", f"/v2/order/{sample.order_id}")
                top = schemas.unwrap(raw) or {}
                detail = top.get("order_detail") or {}
                out(f"Javob kalitlari: {sorted(top)[:40]}")
                for key in TOP_KEYS:
                    out(f"  {key}: {short(top.get(key))}")
                out("  order_detail ichida:")
                for key in LOYALTY_KEYS:
                    out(f"    {key}: {short(detail.get(key, top.get(key)))}")
                items = detail.get("order_items") or []
                out(f"  mahsulotlar soni: {len(items)}")
                if items:
                    first = items[0]
                    out(f"  1-mahsulot kalitlari: {sorted(first)[:40]}")
                out(f"  Chek: #{sample.external_id}, {sample.total} so'm")
                out("  Barcha son maydonlari (cashback qaysi maydonda kelishini topish uchun):")
                for line in numeric_fields(top):
                    out(f"    {line}")
                parsed = schemas.parse_order(raw, settings.timezone)
                out(
                    f"Bot shunday tushunadi: summa {parsed.total}, qo'shilgan cashback {parsed.cashback_earned}, "
                    f"ishlatilgan {parsed.cashback_spent}, pul bilan {parsed.paid}, vaqt {parsed.created_at}"
                )
            except BillzError as err:
                problems += 1
                out(f"XATO {err.status}: {err.message} (cheklarni ko'rishga ruxsat kerak)")

            out("\n=== 5. Chekdagi mijoz ID'si bilan balans ===")
            try:
                balance = await api.get_customer_balance(sample.customer_id)
                out(f"OK. /v1/customer/<chekdagi customer_id> ishladi, balans: {balance} so'm")
            except BillzError as err:
                problems += 1
                out(f"XATO {err.status}: {err.message}. Chekdagi ID mijoz ID'si bilan mos emas bo'lishi mumkin.")

        if phone:
            out("\n=== 6. Mijozni telefon bo'yicha topish ===")
            normalized = normalize_phone(phone)
            if not normalized:
                out("Telefon raqami noto'g'ri.")
            else:
                for variant in schemas.phone_search_variants(normalized):
                    try:
                        found = await api.find_clients(phone=variant)
                        matched = sum(schemas.client_has_phone(c, normalized) for c in found)
                        label = f"- qidiruv '...{variant[-4:]}' ko'rinishida"
                        out(f"{label}: {len(found)} ta natija, {matched} tasi shu raqam")
                    except BillzError as err:
                        out(f"- qidiruv '...{variant[-4:]}' ko'rinishida: XATO {err.status} {err.message}")
                try:
                    client = await api.find_client_by_phone(normalized)
                except BillzError as err:
                    problems += 1
                    client = None
                    out(f"XATO {err.status}: {err.message} (mijozlarni ko'rishga ruxsat kerak)")
                if client is None:
                    problems += 1
                    out("Bot bu mijozni topa olmaydi. Billz'da shu telefon bilan mijoz bormi, tekshiring.")
                else:
                    chat = "bor" if client.chat_id else "yo'q"
                    out(
                        f"Bot topadigan mijoz: ID {client.id} | {', '.join(client.phone_numbers)} | "
                        f"balans {client.balance} | tug'ilgan kun {client.birth_date} | chat_id {chat}"
                    )
                    try:
                        via_customer = await api.get_customer_balance(client.id)
                        same = "mos" if via_customer == client.balance else "FARQ BOR"
                        out(f"  /v1/customer/{client.id}: balans {via_customer} ({same})")
                    except BillzError as err:
                        problems += 1
                        out(f"  /v1/customer/{client.id}: XATO {err.status} {err.message}")

        out("\n=== Xulosa ===")
        out("Muammo topilmadi." if problems == 0 else f"{problems} ta muammo bor: yuqoridagi XATO qatorlariga qarang.")
        out("Billz'ga hech narsa yozilmadi.")
        return 0 if problems == 0 else 2
    finally:
        await close()
        RESULT_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\nNatija saqlandi: {RESULT_FILE}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Billz API'ni faqat o'qib tekshirish")
    parser.add_argument("--phone", help="Billz'dagi biror mijoz telefoni, masalan 901234567")
    parser.add_argument("--days", type=int, default=7, help="Necha kunlik cheklar ko'rilsin (standart 7)")
    parser.add_argument("--chek", help="Aniq chek raqami (Billz'dagi Sale #...), masalan 010102091226")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args.phone, args.days, args.chek)))


if __name__ == "__main__":
    main()
