class BillzError(Exception):
    """Billz API xatosi. `status` - HTTP kodi, `correlation_id` - Billz qo'llab-quvvatlashi uchun."""

    def __init__(self, status: int, message: str, correlation_id: str = "") -> None:
        super().__init__(f"Billz {status}: {message}")
        self.status = status
        self.message = message
        self.correlation_id = correlation_id


class BillzAuthError(BillzError):
    """Kalit noto'g'ri yoki ruxsat yo'q (401/403). Qayta urinish yordam bermaydi."""


class BillzTimeout(BillzError):
    """408: asinxron natija kutib bo'lmadi. Amal bajarilgan bo'lishi mumkin: holatni alohida tekshiring."""


class BillzUnavailable(BillzError):
    """Tarmoq xatosi, 429 yoki 5xx bir necha urinishdan keyin ham davom etdi."""
