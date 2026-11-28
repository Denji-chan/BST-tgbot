from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from utils.billz_api import schemas

TZ = ZoneInfo("Asia/Tashkent")


def test_unwrap_and_to_int():
    assert schemas.unwrap({"code": 200, "message": "ok", "data": {"a": 1}}) == {"a": 1}
    assert schemas.unwrap({"clients": [], "count": 0}) == {"clients": [], "count": 0}
    assert schemas.to_int(1234.6) == 1235
    assert schemas.to_int(None) == 0
    assert schemas.to_int("abc") == 0


def test_parse_datetime_variants():
    utc = UTC
    assert schemas.parse_datetime("2026-12-01T09:00:00Z", TZ) == datetime(2026, 12, 1, 9, tzinfo=utc)
    assert schemas.parse_datetime("2026-12-01 14:00:00", TZ) == datetime(2026, 12, 1, 9, tzinfo=utc)  # Toshkent
    assert schemas.parse_datetime("01.12.2026 14:00", TZ) == datetime(2026, 12, 1, 9, tzinfo=utc)
    assert schemas.parse_datetime("", TZ) is None
    assert schemas.parse_datetime("noto'g'ri", TZ) is None


def test_parse_clients():
    body = {
        "count": 1,
        "clients": [
            {
                "id": "c1",
                "first_name": "Malika",
                "last_name": "K",
                "phone_numbers": ["+998901234567"],
                "birth_date": "2004-05-14",
                "gender": "female",
                "balance": 12500.0,
                "chat_id": "777",
            }
        ],
    }
    count, clients = schemas.parse_clients(body)
    assert count == 1
    c = clients[0]
    assert (c.id, c.balance, c.birth_date, c.chat_id) == ("c1", 12500, date(2004, 5, 14), "777")
    assert schemas.gender_code(c.gender) == 2
    assert schemas.gender_code("") == 0


def test_parse_order_with_cashback_fields():
    body = {
        "id": "o1",
        "order_type": "SALE",
        "customer_id": "c1",
        "parent_id": "",
        "created_at_utc": "2026-12-01T09:00:00Z",
        "order_detail": {
            "total_price": 250000.0,
            "loyalty_balance_income": 7350.0,
            "loyalty_balance_outcome": 5000.0,
            "not_loyalty_payment": 245000.0,
            "order_items": [
                {"name": "Ko'ylak", "measurement_value": 1, "sale_price": 150000.0, "total_price": 150000.0},
                {"product": {"name": "Shim"}, "measurement_value": 2, "price": 50000.0, "total_price": 100000.0},
            ],
        },
    }
    order = schemas.parse_order(body, TZ)
    assert (order.order_type, order.customer_id, order.total) == ("SALE", "c1", 250000)
    assert (order.cashback_earned, order.cashback_spent, order.paid) == (7350, 5000, 245000)
    assert order.created_at == datetime(2026, 12, 1, 9, tzinfo=UTC)
    assert [(i.name, i.quantity, i.price, i.amount) for i in order.items] == [
        ("Ko'ylak", 1, 150000, 150000),
        ("Shim", 2, 50000, 100000),
    ]


def test_parse_order_fallbacks():
    body = {
        "data": {
            "id": "o2",
            "order_type": "return",
            "customer_id": "c1",
            "parent_id": "o1",
            "sold_at": "2026-12-02 15:30:00",
            "order_detail": {"total_price": -100000.0, "loyalty_payment": 3000.0},
        },
        "code": 200,
    }
    order = schemas.parse_order(body, TZ)
    assert order.order_type == "RETURN"
    assert order.parent_id == "o1"
    assert order.total == 100000
    assert order.cashback_spent == 3000  # loyalty_balance_outcome bo'lmasa loyalty_payment
    assert order.paid == 97000  # not_loyalty_payment bo'lmasa total - spent
    assert order.created_at.astimezone(TZ).hour == 15


def test_parse_transactions():
    body = {
        "rows": [
            {
                "order_id": "o1",
                "external_id": "1001",
                "customer_id": "c1",
                "order_type": "sale",
                "total_price": 150000.0,
                "discount_percent": 10,
            },
            {"order_id": ""},
        ],
        "count": 2,
    }
    count, rows = schemas.parse_transactions(body)
    assert count == 2 and len(rows) == 1
    assert (rows[0].order_type, rows[0].discount_percent, rows[0].external_id) == ("SALE", 10, "1001")


def test_parse_async_result():
    ok = schemas.parse_async_result({"status_code": 200, "error": {"code": "", "message": ""}, "correlation_id": "x"})
    assert ok.ok
    assert schemas.parse_async_result({"message": "corr-1"}).ok  # HTTP kanalsiz javob
    bad = schemas.parse_async_result({"status_code": 422, "error": {"code": "BAD", "message": "no"}})
    assert not bad.ok and bad.error_code == "BAD"
