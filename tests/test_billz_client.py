"""Billz klienti: soxta server bilan (tarmoqsiz). Javob shakllari docs.billz.io dagi hujjatdan olingan."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from utils.billz_api import schemas
from utils.billz_api.client import PLATFORM_ID, BillzApi, MemoryTokenStore
from utils.billz_api.errors import BillzAuthError, BillzError, BillzTimeout, BillzUnavailable

TZ = ZoneInfo("Asia/Tashkent")
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def login_body(access="A1", refresh="R1", expires_in=15 * 24 * 3600):
    return {
        "code": 200,
        "message": "ok",
        "error": None,
        "data": {"access_token": access, "refresh_token": refresh, "token_type": "Bearer", "expires_in": expires_in},
    }


class FakeServer:
    """Har bir (method, path) uchun javoblar navbati. So'rovlar `calls` ga yoziladi."""

    def __init__(self):
        self.routes: dict[tuple[str, str], list[tuple[int, object]]] = {}
        self.calls: list[dict] = []

    def add(self, method, path, *responses):
        self.routes.setdefault((method, path), []).extend(responses)

    async def __call__(self, method, url, headers, params, json):
        path = url.replace("https://api.test", "")
        self.calls.append({"method": method, "path": path, "headers": headers, "params": params, "json": json})
        queue = self.routes.get((method, path))
        if not queue:
            return 404, {"message": "not found"}
        return queue.pop(0) if len(queue) > 1 else queue[0]


class Clock:
    def __init__(self):
        self.t = 0.0
        self.slept: list[float] = []

    def __call__(self):
        return self.t

    async def sleep(self, seconds):
        self.slept.append(seconds)
        self.t += seconds


def make_api(server, read_only=False, store=None, now=NOW):
    clock = Clock()
    api = BillzApi(
        "SECRET",
        "https://api.test",
        TZ,
        server,
        token_store=store or MemoryTokenStore(),
        read_only=read_only,
        sleep=clock.sleep,
        clock=clock,
        now=lambda: now,
    )
    return api, clock


def run(coro):
    return asyncio.run(coro)


def test_login_then_request_with_headers():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add("GET", "/v1/customer/c1", (200, {"id": "c1", "balance": 12500.0}))
    api, _ = make_api(server)
    assert run(api.get_customer_balance("c1")) == 12500
    login, call = server.calls
    assert login["json"] == {"secret_token": "SECRET"}
    assert login["headers"]["platform-id"] == PLATFORM_ID
    assert call["headers"]["Authorization"] == "Bearer A1"


def test_tokens_reused_from_store():
    server = FakeServer()
    server.add("GET", "/v1/customer/c1", (200, {"balance": 1}))
    store = MemoryTokenStore()
    store.tokens = schemas.Tokens("SAVED", "R", NOW + timedelta(days=10))
    api, _ = make_api(server, store=store)
    run(api.get_customer_balance("c1"))
    assert [c["path"] for c in server.calls] == ["/v1/customer/c1"]
    assert server.calls[0]["headers"]["Authorization"] == "Bearer SAVED"


def test_401_refreshes_once_and_saves_new_refresh_token():
    server = FakeServer()
    store = MemoryTokenStore()
    store.tokens = schemas.Tokens("OLD", "R-OLD", NOW + timedelta(days=10))
    server.add("GET", "/v1/customer/c1", (401, {"message": "expired"}), (200, {"balance": 5}))
    server.add("POST", "/v2/auth/refresh", (200, login_body("NEW", "R-NEW")))
    api, _ = make_api(server, store=store)
    assert run(api.get_customer_balance("c1")) == 5
    refresh = next(c for c in server.calls if c["path"] == "/v2/auth/refresh")
    assert refresh["json"] == {"refresh_token": "R-OLD"}
    assert store.tokens.refresh_token == "R-NEW"
    assert server.calls[-1]["headers"]["Authorization"] == "Bearer NEW"


def test_failed_refresh_falls_back_to_login():
    server = FakeServer()
    store = MemoryTokenStore()
    store.tokens = schemas.Tokens("OLD", "R-OLD", NOW + timedelta(days=10))
    server.add("GET", "/v1/customer/c1", (401, {}), (200, {"balance": 7}))
    server.add("POST", "/v2/auth/refresh", (400, {"message": "invalid_grant"}))
    server.add("POST", "/v1/auth/login", (200, login_body("FRESH", "R2")))
    api, _ = make_api(server, store=store)
    assert run(api.get_customer_balance("c1")) == 7
    assert store.tokens.access_token == "FRESH"


def test_proactive_refresh_before_expiry():
    server = FakeServer()
    store = MemoryTokenStore()
    store.tokens = schemas.Tokens("OLD", "R-OLD", NOW + timedelta(hours=5))
    server.add("POST", "/v2/auth/refresh", (200, login_body("NEW", "R-NEW")))
    server.add("GET", "/v1/customer/c1", (200, {"balance": 1}))
    api, _ = make_api(server, store=store)
    run(api.get_customer_balance("c1"))
    assert server.calls[0]["path"] == "/v2/auth/refresh"


def test_403_is_auth_error():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (403, {"code": 403, "message": "key not activated"}))
    api, _ = make_api(server)
    with pytest.raises(BillzAuthError):
        run(api.get_customer_balance("c1"))


def test_429_backoff_then_success():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add("GET", "/v1/customer/c1", (429, {}), (429, {}), (200, {"balance": 3}))
    api, clock = make_api(server)
    assert run(api.get_customer_balance("c1")) == 3
    assert 1.0 in clock.slept and 2.0 in clock.slept


def test_5xx_exhausted():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add("GET", "/v1/customer/c1", (500, {"message": "boom"}))
    api, _ = make_api(server)
    with pytest.raises(BillzUnavailable):
        run(api.get_customer_balance("c1"))


def test_rate_limit_spacing():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add("GET", "/v1/customer/c1", (200, {"balance": 1}))
    api, clock = make_api(server)
    for _ in range(3):
        run(api.get_customer_balance("c1"))
    assert len([s for s in clock.slept if s > 0]) >= 3  # har bir so'rovdan oldin ~0.6 s


def test_set_balance_waits_for_result():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add(
        "PATCH",
        "/v1/customer/set-balance/c1",
        (200, {"status_code": 200, "error": {"code": "", "message": ""}, "correlation_id": "x"}),
    )
    api, _ = make_api(server)
    assert run(api.set_balance("c1", 30000)) is True
    call = server.calls[-1]
    assert call["json"] == {"balance": 30000}
    assert call["headers"]["Billz-Response-Channel"] == "HTTP"


def test_set_balance_async_error_raises():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add(
        "PATCH",
        "/v1/customer/set-balance/c1",
        (200, {"status_code": 400, "error": {"code": "VALIDATION", "message": "bad"}, "correlation_id": "x"}),
    )
    api, _ = make_api(server)
    with pytest.raises(BillzError):
        run(api.set_balance("c1", 10))


def test_timeout_408():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add("PATCH", "/v1/customer/set-balance/c1", (408, {"correlation_id": "c", "error": {"code": "TIMEOUT"}}))
    api, _ = make_api(server)
    with pytest.raises(BillzTimeout):
        run(api.set_balance("c1", 10))


def test_read_only_never_writes():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add("GET", "/v1/customer/c1", (200, {"balance": 100}))
    api, _ = make_api(server, read_only=True)
    assert run(api.set_balance("c1", 5)) is False
    assert run(api.add_to_balance("c1", 30000)) is None
    assert (
        run(
            api.create_client(
                phone="+998901234567", first_name="A", last_name="B", birth_date=date(2004, 5, 14), chat_id="1"
            )
        )
        is None
    )
    assert all(c["method"] in ("GET", "POST") and c["path"] != "/v1/client" for c in server.calls)
    assert not any(c["method"] == "PATCH" for c in server.calls)


def test_add_to_balance_reads_then_writes():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add("GET", "/v1/customer/c1", (200, {"balance": 12000}))
    server.add("PATCH", "/v1/customer/set-balance/c1", (200, {"status_code": 200, "error": {"code": ""}}))
    api, _ = make_api(server)
    assert run(api.add_to_balance("c1", 30000)) == 42000
    assert server.calls[-1]["json"] == {"balance": 42000}
    server2 = FakeServer()
    server2.add("POST", "/v1/auth/login", (200, login_body()))
    server2.add("GET", "/v1/customer/c1", (200, {"balance": 1000}))
    server2.add("PATCH", "/v1/customer/set-balance/c1", (200, {"status_code": 200, "error": {"code": ""}}))
    api2, _ = make_api(server2)
    assert run(api2.add_to_balance("c1", -5000)) == 0  # manfiy bo'lmaydi


def test_transactions_falls_back_to_repeated_params():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add(
        "GET",
        "/v1/transaction-report-table",
        (400, {"message": "invalid order_types"}),
        (
            200,
            {
                "rows": [{"order_id": "o1", "customer_id": "c1", "order_type": "SALE", "total_price": 150000.0}],
                "count": 1,
            },
        ),
    )
    api, _ = make_api(server)
    count, rows = run(api.transactions(date(2026, 12, 1), date(2026, 12, 1), shop_ids=["s1"]))
    assert count == 1 and rows[0].order_id == "o1" and rows[0].total == 150000
    first, second = [c for c in server.calls if c["path"] == "/v1/transaction-report-table"]
    assert ("order_types", "SALE,RETURN,EXCHANGE") in first["params"]
    assert ("order_types", "RETURN") in second["params"]
    assert ("shop_ids", "s1") in second["params"]


def test_transactions_without_shop_id_uses_all_shops():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add("GET", "/v1/shop", (200, {"count": 2, "shops": [{"id": "s1", "name": "A"}, {"id": "s2", "name": "B"}]}))
    server.add("GET", "/v1/transaction-report-table", (200, {"rows": [], "count": 0}))
    api, _ = make_api(server)
    run(api.transactions(date(2026, 12, 1), date(2026, 12, 1)))
    run(api.transactions(date(2026, 12, 1), date(2026, 12, 1)))
    report = [c for c in server.calls if c["path"] == "/v1/transaction-report-table"]
    assert ("shop_ids", "s1,s2") in report[0]["params"]
    assert len([c for c in server.calls if c["path"] == "/v1/shop"]) == 1  # keshlanadi


def test_create_and_update_client_payloads():
    server = FakeServer()
    server.add("POST", "/v1/auth/login", (200, login_body()))
    server.add("POST", "/v1/client", (200, {"id": "NEW-ID"}))
    server.add("PUT", "/v1/client/c1", (200, "success"))
    api, _ = make_api(server)
    new_id = run(
        api.create_client(
            phone="+998901234567", first_name="Malika", last_name="K", birth_date=date(2004, 5, 14), chat_id="777"
        )
    )
    assert new_id == "NEW-ID"
    assert server.calls[-1]["json"]["date_of_birth"] == "2004-05-14"
    client = schemas.BillzClient("c1", "Mal", "Kar", ["+998901234567"], None, "female", "", 0)
    run(api.update_client(client, chat_id="777", birth_date=date(2004, 5, 14)))
    put = server.calls[-1]["json"]
    # PUT to'liq almashtiradi: barcha maydonlar yuborilishi shart
    assert put == {
        "phone_number": ["+998901234567"],
        "first_name": "Mal",
        "last_name": "Kar",
        "gender": 2,
        "date_of_birth": "2004-05-14",
        "chat_id": "777",
    }
