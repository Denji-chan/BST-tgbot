from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from services.cashback import (
    InsufficientCashback,
    Lot,
    active_balance,
    allocate_fifo,
    expires_at_for,
    nearest_expiry,
    select_expired,
)

TZ = ZoneInfo("Asia/Tashkent")
UTC = UTC


def dt(y, m, d, h=12):
    return datetime(y, m, d, h, tzinfo=TZ)


# --- 90 kun ---


def test_expiry_is_90_days_from_earning_day():
    earned = dt(2026, 9, 1, 23)  # 1-sentabr kechqurun
    expires = expires_at_for(earned, TZ, 90)
    assert expires.tzinfo is not None
    assert expires.astimezone(TZ) == datetime(2026, 11, 30, 0, 0, tzinfo=TZ)
    assert expires.utcoffset() == timedelta(0)


def test_expiry_uses_local_day_not_utc_day():
    # 1-sentabr 02:00 Toshkent = 31-avgust 21:00 UTC. Mahalliy kun hisoblanadi.
    earned = dt(2026, 9, 1, 2)
    assert expires_at_for(earned, TZ, 90).astimezone(TZ).date() == date(2026, 11, 30)


# --- FIFO ---


def _lots():
    return [
        Lot(id=2, remaining=10_000, expires_at=dt(2027, 1, 20)),
        Lot(id=1, remaining=3_000, expires_at=dt(2026, 12, 5)),
    ]


def test_fifo_takes_oldest_first():
    assert allocate_fifo(_lots(), 8_000) == [(1, 3_000), (2, 5_000)]


def test_fifo_exact_and_zero():
    assert allocate_fifo(_lots(), 3_000) == [(1, 3_000)]
    assert allocate_fifo(_lots(), 0) == []


def test_fifo_insufficient():
    with pytest.raises(InsufficientCashback):
        allocate_fifo(_lots(), 13_001)


def test_fifo_same_expiry_by_id():
    lots = [Lot(id=5, remaining=100, expires_at=dt(2026, 12, 1)), Lot(id=3, remaining=100, expires_at=dt(2026, 12, 1))]
    assert allocate_fifo(lots, 150) == [(3, 100), (5, 50)]


# --- Kuyish va balans ---


def test_select_expired_and_active_balance():
    now = dt(2026, 12, 6)
    lots = _lots() + [Lot(id=3, remaining=0, expires_at=dt(2026, 11, 1))]
    assert [lot.id for lot in select_expired(lots, now)] == [1]
    assert active_balance(lots, now) == 10_000


def test_nearest_expiry_sums_same_day():
    now = dt(2026, 12, 1)
    lots = _lots() + [Lot(id=3, remaining=500, expires_at=dt(2026, 12, 5, 0))]
    assert nearest_expiry(lots, now, TZ) == (date(2026, 12, 5), 3_500)


def test_nearest_expiry_empty():
    assert nearest_expiry([], dt(2026, 12, 1), TZ) is None
    assert nearest_expiry([Lot(id=1, remaining=0, expires_at=dt(2027, 1, 1))], dt(2026, 12, 1), TZ) is None
