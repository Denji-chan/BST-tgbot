"""Billz 2.0 Public API klienti.

- Kirish: POST /v1/auth/login {"secret_token"} -> access (15 kun) va bir martalik refresh token.
- Yangilash: POST /v2/auth/refresh. Ishlatilgan refresh tokenni qayta yuborish butun sessiyani
  bekor qiladi, shuning uchun tokenlar bazada saqlanadi va yangilash bitta qulf ostida.
- Tezlik: IP bo'yicha ~2 so'rov/soniya. Klient so'rovlar orasida kamida MIN_INTERVAL kutadi.
- Xatolar: 401 -> token yangilanadi va bir marta qayta uriniladi; 429 -> eksponensial kutish;
  5xx -> 2 marta qayta urinish; 408 -> BillzTimeout (yozuvni ko'r-ko'rona takrorlamaymiz).
- READ_ONLY rejimida Billz'ga yozadigan metodlar hech narsa yubormaydi, faqat logga yozadi.

HTTP so'rov "transport" orqali yuboriladi: ishda aiohttp, testlarda soxta transport.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from utils.billz_api import schemas
from utils.billz_api.errors import BillzAuthError, BillzError, BillzTimeout, BillzUnavailable

logger = logging.getLogger(__name__)

PLATFORM_ID = "7d4a4c38-dd84-4902-b744-0488b80a4c01"  # integratsiyalar uchun doimiy qiymat (hujjatdan)
MIN_INTERVAL = 0.6  # soniya, ~1.7 so'rov/soniya
RETRY_429_DELAYS = (1.0, 2.0, 4.0, 8.0)
RETRY_5XX_DELAYS = (2.0, 5.0)
REFRESH_BEFORE = timedelta(days=1)  # access token tugashiga 1 kun qolganda yangilanadi

# Transport: (method, url, headers, params, json) -> (status, body); params - lug'at yoki (kalit, qiymat) ro'yxati
Transport = Callable[[str, str, dict, Any, Any], Awaitable[tuple[int, Any]]]


class TokenStore(Protocol):
    async def load(self) -> schemas.Tokens | None: ...

    async def save(self, tokens: schemas.Tokens | None) -> None: ...


class MemoryTokenStore:
    def __init__(self) -> None:
        self.tokens: schemas.Tokens | None = None

    async def load(self) -> schemas.Tokens | None:
        return self.tokens

    async def save(self, tokens: schemas.Tokens | None) -> None:
        self.tokens = tokens


def _error_message(body: Any) -> str:
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("code") or body.get("message") or "")
        return str(body.get("message") or err or "")
    return str(body)[:200]


class BillzApi:
    def __init__(
        self,
        secret_token: str,
        base_url: str,
        tz: ZoneInfo,
        transport: Transport,
        token_store: TokenStore | None = None,
        read_only: bool = True,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._secret = secret_token
        self._base = base_url.rstrip("/")
        self._tz = tz
        self._transport = transport
        self._store = token_store or MemoryTokenStore()
        self.read_only = read_only
        self._sleep = sleep
        self._clock = clock
        self._now = now
        self._tokens: schemas.Tokens | None = None
        self._tokens_loaded = False
        self._auth_lock = asyncio.Lock()
        self._rate_lock = asyncio.Lock()
        self._last_request = 0.0
        self._repeat_array_params = False  # massiv parametrlarini takrorlab yuborish (vergul ishlamasa)
        self._shop_ids: list[str] | None = None  # .env da BILLZ_SHOP_ID bo'lmasa, Billz'dan olinadi

    # ---------- past daraja ----------

    async def _throttle(self) -> None:
        async with self._rate_lock:
            wait = MIN_INTERVAL - (self._clock() - self._last_request)
            if wait > 0:
                await self._sleep(wait)
            self._last_request = self._clock()

    async def _send(self, method: str, path: str, *, params=None, json=None, headers=None) -> tuple[int, Any]:
        """Bitta so'rov: tezlik chegarasi, 429 va 5xx uchun qayta urinish."""
        url = f"{self._base}{path}"
        all_headers = {"platform-id": PLATFORM_ID, "Content-Type": "application/json", **(headers or {})}
        attempt_429 = attempt_5xx = 0
        while True:
            await self._throttle()
            try:
                status, body = await self._transport(method, url, all_headers, params, json)
            except (TimeoutError, OSError) as err:
                status, body = 503, {"message": f"tarmoq xatosi: {err!r}"}
            if status == 429 and attempt_429 < len(RETRY_429_DELAYS):
                await self._sleep(RETRY_429_DELAYS[attempt_429])
                attempt_429 += 1
                continue
            if status >= 500 and attempt_5xx < len(RETRY_5XX_DELAYS):
                await self._sleep(RETRY_5XX_DELAYS[attempt_5xx])
                attempt_5xx += 1
                continue
            return status, body

    @staticmethod
    def _raise_for(status: int, body: Any) -> None:
        if status < 400:
            return
        message = _error_message(body)
        corr = body.get("correlation_id", "") if isinstance(body, dict) else ""
        if status in (401, 403):
            raise BillzAuthError(status, message, corr)
        if status == 408:
            raise BillzTimeout(status, message, corr)
        if status == 429 or status >= 500:
            raise BillzUnavailable(status, message, corr)
        raise BillzError(status, message, corr)

    # ---------- avtorizatsiya ----------

    async def _set_tokens(self, tokens: schemas.Tokens | None) -> None:
        self._tokens = tokens
        await self._store.save(tokens)

    async def login(self) -> schemas.Tokens:
        status, body = await self._send("POST", "/v1/auth/login", json={"secret_token": self._secret})
        self._raise_for(status, body)
        tokens = schemas.parse_tokens(body, self._now())
        await self._set_tokens(tokens)
        logger.info("Billz: tizimga kirildi")
        return tokens

    async def _refresh(self) -> schemas.Tokens:
        current = self._tokens
        if current is None or not current.refresh_token:
            return await self.login()
        status, body = await self._send("POST", "/v2/auth/refresh", json={"refresh_token": current.refresh_token})
        if status >= 400:
            logger.warning("Billz: token yangilanmadi (%s), qaytadan kiramiz", status)
            await self._set_tokens(None)
            return await self.login()
        tokens = schemas.parse_tokens(body, self._now())
        if not tokens.refresh_token:  # yangi refresh berilmagan bo'lsa, eskisi endi ishlatilgan
            tokens = schemas.Tokens(tokens.access_token, "", tokens.expires_at)
        await self._set_tokens(tokens)
        return tokens

    async def _access_token(self, force_refresh_from: str | None = None) -> str:
        async with self._auth_lock:
            if not self._tokens_loaded:
                self._tokens = await self._store.load()
                self._tokens_loaded = True
            if force_refresh_from is not None:
                # Boshqa so'rov allaqachon yangilagan bo'lsa, qayta yangilamaymiz (refresh bir martalik)
                if self._tokens is None or self._tokens.access_token == force_refresh_from:
                    await self._refresh()
            elif self._tokens is None:
                await self.login()
            elif self._tokens.expires_at - self._now() < REFRESH_BEFORE:
                await self._refresh()
            assert self._tokens is not None
            return self._tokens.access_token

    async def request(self, method: str, path: str, *, params=None, json=None, headers=None) -> Any:
        token = await self._access_token()
        auth = {"Authorization": f"Bearer {token}", **(headers or {})}
        status, body = await self._send(method, path, params=params, json=json, headers=auth)
        if status == 401:
            token = await self._access_token(force_refresh_from=token)
            auth["Authorization"] = f"Bearer {token}"
            status, body = await self._send(method, path, params=params, json=json, headers=auth)
        self._raise_for(status, body)
        return body

    # ---------- o'qish ----------

    async def shops(self) -> list[dict]:
        body = schemas.unwrap(await self.request("GET", "/v1/shop", params={"page": 1, "limit": 100}))
        if isinstance(body, dict):
            return list(body.get("shops") or body.get("rows") or [])
        return list(body or [])

    async def shop_ids(self) -> list[str]:
        """Barcha do'konlar ID'lari. Hisobot shop_ids'siz ishlamaydi ("Wrong shopID")."""
        if self._shop_ids is None:
            shops = await self.shops()
            ids = [str(shop["id"]) for shop in shops if isinstance(shop, dict) and shop.get("id")]
            if not ids:
                raise BillzError(400, "Billz'da do'kon topilmadi: .env ga BILLZ_SHOP_ID yozing")
            names = ", ".join(str(shop.get("name") or shop["id"]) for shop in shops if shop.get("id"))
            logger.info("Billz do'konlari: %s", names)
            self._shop_ids = ids
        return list(self._shop_ids)

    async def find_clients(self, *, phone: str | None = None, chat_id: str | None = None) -> list[schemas.BillzClient]:
        params: dict[str, Any] = {"page": 1, "limit": 10}
        if phone:
            params["phone_number"] = phone
        if chat_id:
            params["chat_id"] = chat_id
        _, clients = schemas.parse_clients(await self.request("GET", "/v1/client", params=params))
        return clients

    async def find_client_by_phone(self, phone: str) -> schemas.BillzClient | None:
        """Mijozni telefon bo'yicha topadi. Natijadagi raqam haqiqatan mos kelishi tekshiriladi.

        Billz qidiruv parametrini e'tiborsiz qoldirsa ham, begona mijoz bog'lanib qolmaydi.
        """
        for variant in schemas.phone_search_variants(phone):
            try:
                clients = await self.find_clients(phone=variant)
            except BillzAuthError:
                raise
            except BillzError as err:
                logger.info("Billz: %s ko'rinishida qidirib bo'lmadi: %s", variant[-4:], err)
                continue
            for client in clients:
                if schemas.client_has_phone(client, phone):
                    return client
        return None

    async def get_customer_balance(self, client_id: str) -> int:
        body = schemas.unwrap(await self.request("GET", f"/v1/customer/{client_id}"))
        return schemas.to_int((body or {}).get("balance"))

    async def transactions(
        self,
        start: date,
        end: date,
        *,
        page: int = 1,
        limit: int = 100,
        shop_ids: list[str] | None = None,
    ) -> tuple[int, list[schemas.TransactionRow]]:
        if not shop_ids:
            shop_ids = await self.shop_ids()
        arrays = {"order_types": list(schemas.ORDER_TYPES), "shop_ids": list(shop_ids)}
        base: list[tuple[str, Any]] = [
            ("start_date", start.isoformat()),
            ("end_date", end.isoformat()),
            ("page", page),
            ("limit", limit),
        ]

        def build(repeat: bool) -> list[tuple[str, Any]]:
            params = list(base)
            for key, values in arrays.items():
                if not values:
                    continue
                if repeat:
                    params.extend((key, v) for v in values)
                else:
                    params.append((key, ",".join(values)))
            return params

        try:
            body = await self.request("GET", "/v1/transaction-report-table", params=build(self._repeat_array_params))
        except BillzError as err:
            # Hujjatda massiv qanday yuborilishi aniq emas: vergul ishlamasa, takrorlangan parametr bilan.
            if err.status != 400 or self._repeat_array_params:
                raise
            self._repeat_array_params = True
            body = await self.request("GET", "/v1/transaction-report-table", params=build(True))
        return schemas.parse_transactions(body)

    async def get_order(self, order_id: str) -> schemas.OrderDetail:
        return schemas.parse_order(await self.request("GET", f"/v2/order/{order_id}"), self._tz)

    # ---------- yozish (READ_ONLY rejimida o'tkazib yuboriladi) ----------

    async def create_client(
        self, *, phone: str, first_name: str, last_name: str, birth_date: date, chat_id: str
    ) -> str | None:
        payload = {
            "phone_number": phone,
            "first_name": first_name,
            "last_name": last_name,
            "date_of_birth": birth_date.isoformat(),
            "chat_id": chat_id,
        }
        if self.read_only:
            logger.info("Billz READ_ONLY: mijoz yaratilmadi (%s %s)", first_name, last_name)
            return None
        body = schemas.unwrap(await self.request("POST", "/v1/client", json=payload))
        client_id = str((body or {}).get("id") or "")
        if not client_id:
            raise BillzError(200, "Mijoz yaratildi, lekin javobda id yo'q")
        return client_id

    async def update_client(self, client: schemas.BillzClient, *, chat_id: str, birth_date: date | None) -> bool:
        """PUT ma'lumotni TO'LIQ almashtiradi: barcha maydonlar mavjud qiymatlari bilan qayta yuboriladi."""
        payload = {
            "phone_number": client.phone_numbers,
            "first_name": client.first_name,
            "last_name": client.last_name,
            "gender": schemas.gender_code(client.gender),
            "date_of_birth": (client.birth_date or birth_date).isoformat() if (client.birth_date or birth_date) else "",
            "chat_id": chat_id,
        }
        if self.read_only:
            logger.info("Billz READ_ONLY: mijoz %s yangilanmadi (chat_id)", client.id)
            return False
        await self.request("PUT", f"/v1/client/{client.id}", json=payload)
        return True

    async def set_balance(self, client_id: str, balance: int) -> bool:
        """Cashback balansini YANGI QIYMATGA o'rnatadi (qo'shmaydi). Natija kutiladi."""
        balance = max(0, int(balance))
        if self.read_only:
            logger.info("Billz READ_ONLY: %s balansi %s ga o'zgartirilmadi", client_id, balance)
            return False
        body = await self.request(
            "PATCH",
            f"/v1/customer/set-balance/{client_id}",
            json={"balance": balance},
            headers={"Billz-Response-Channel": "HTTP"},
        )
        result = schemas.parse_async_result(body)
        if not result.ok:
            raise BillzError(result.status_code, result.error_message or result.error_code, result.correlation_id)
        return True

    async def add_to_balance(self, client_id: str, delta: int) -> int | None:
        """Joriy balansni o'qib, unga `delta` qo'shib yozadi. Yangi balansni qaytaradi (READ_ONLY'da None)."""
        current = await self.get_customer_balance(client_id)
        new_balance = max(0, current + delta)
        written = await self.set_balance(client_id, new_balance)
        return new_balance if written else None


def aiohttp_transport(timeout_seconds: float = 650) -> tuple[Transport, Callable[[], Awaitable[None]]]:
    """aiohttp asosidagi transport va uni yopish funksiyasi. 650 s: asinxron kutish 600 s bo'lishi mumkin."""
    import aiohttp

    session: aiohttp.ClientSession | None = None

    async def transport(method: str, url: str, headers: dict, params: Any, json: Any) -> tuple[int, Any]:
        nonlocal session
        if session is None or session.closed:
            session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout_seconds))
        async with session.request(method, url, headers=headers, params=params, json=json) as response:
            try:
                body = await response.json(content_type=None)
            except (ValueError, aiohttp.ContentTypeError):
                body = {"message": (await response.text())[:500]}
            return response.status, body

    async def close() -> None:
        if session is not None and not session.closed:
            await session.close()

    return transport, close
