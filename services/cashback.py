"""Cashback partiyalari qoidalari (sof funksiyalar, bazaga bog'liq emas). Pul butun so'mda.

Cashbackni qo'shish (3%) va kassada ishlatish Billz'da bo'ladi. Bot Billz natijasini ledger'ga
partiyalar ko'rinishida yozadi: ishlatilgan summa eng eski partiyadan yechiladi (FIFO),
90 kun o'tgan partiya qoldig'i kuyadi.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


class InsufficientCashback(Exception):
    pass


@dataclass(frozen=True)
class Lot:
    """Cashback partiyasi: qachon kuyadi va qancha qolgan."""

    id: int
    remaining: int
    expires_at: datetime


def expires_at_for(earned_at: datetime, tz: ZoneInfo, lifetime_days: int) -> datetime:
    """Olingan kundan boshlab `lifetime_days` kun ishlaydi, keyingi kun 00:00 (mahalliy) da kuyadi."""
    earned_day = earned_at.astimezone(tz).date()
    burn_local = datetime.combine(earned_day + timedelta(days=lifetime_days), time(0, 0), tzinfo=tz)
    return burn_local.astimezone(UTC)


def allocate_fifo(lots: list[Lot], amount: int) -> list[tuple[int, int]]:
    """`amount` ni eng eski partiyalardan yechadi. [(lot_id, olingan summa), ...] qaytaradi."""
    if amount < 0:
        raise ValueError("Summa manfiy bo'lishi mumkin emas")
    plan: list[tuple[int, int]] = []
    left = amount
    for lot in sorted(lots, key=lambda x: (x.expires_at, x.id)):
        if left == 0:
            break
        take = min(lot.remaining, left)
        if take > 0:
            plan.append((lot.id, take))
            left -= take
    if left > 0:
        raise InsufficientCashback(f"Yetishmayapti: {left}")
    return plan


def active_balance(lots: list[Lot], now: datetime) -> int:
    return sum(lot.remaining for lot in lots if lot.remaining > 0 and lot.expires_at > now)


def select_expired(lots: list[Lot], now: datetime) -> list[Lot]:
    return [lot for lot in lots if lot.remaining > 0 and lot.expires_at <= now]


def nearest_expiry(lots: list[Lot], now: datetime, tz: ZoneInfo) -> tuple[date, int] | None:
    """Eng yaqin kuyish sanasi (mahalliy) va o'sha kuni kuyadigan jami summa."""
    active = [lot for lot in lots if lot.remaining > 0 and lot.expires_at > now]
    if not active:
        return None
    first_day = min(lot.expires_at.astimezone(tz).date() for lot in active)
    amount = sum(lot.remaining for lot in active if lot.expires_at.astimezone(tz).date() == first_day)
    return first_day, amount
