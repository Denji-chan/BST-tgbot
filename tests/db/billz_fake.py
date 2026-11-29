"""Testlar uchun soxta Billz (BillzGateway protokoli). Billz o'zi cashbackni hisoblagandek ishlaydi."""

from dataclasses import replace
from datetime import date, datetime

from utils.billz_api.schemas import BillzClient, OrderDetail, OrderItem, TransactionRow, client_has_phone


class FakeGateway:
    def __init__(self, read_only: bool = False) -> None:
        self.read_only = read_only
        self.clients: dict[str, BillzClient] = {}
        self.balances: dict[str, int] = {}
        self.rows: list[TransactionRow] = []
        self.orders: dict[str, OrderDetail] = {}
        self.updates: list[tuple[str, str]] = []
        self.balance_writes: list[tuple[str, int]] = []

    # --- o'qish ---
    async def find_clients(self, *, phone=None, chat_id=None):
        return [c for c in self.clients.values() if phone in c.phone_numbers]

    async def find_client_by_phone(self, phone):
        client = next((c for c in self.clients.values() if client_has_phone(c, phone)), None)
        # Billz qidiruv javobida joriy balans keladi
        return replace(client, balance=self.balances.get(client.id, 0)) if client else None

    async def get_customer_balance(self, client_id):
        return self.balances.get(client_id, 0)

    async def transactions(self, start, end, *, page=1, limit=100, shop_ids=None):
        chunk = self.rows[(page - 1) * limit : page * limit]
        return len(self.rows), chunk

    async def get_order(self, order_id):
        return self.orders[order_id]

    # --- yozish ---
    async def create_client(self, *, phone, first_name, last_name, birth_date, chat_id):
        if self.read_only:
            return None
        client_id = f"new-{len(self.clients) + 1}"
        self.clients[client_id] = BillzClient(client_id, first_name, last_name, [phone], birth_date, "", chat_id, 0)
        return client_id

    async def update_client(self, client, *, chat_id, birth_date):
        if self.read_only:
            return False
        self.updates.append((client.id, chat_id))
        return True

    async def add_to_balance(self, client_id, delta):
        if self.read_only:
            return None
        new = max(0, self.balances.get(client_id, 0) + delta)
        self.balances[client_id] = new
        self.balance_writes.append((client_id, delta))
        return new

    # --- test yordamchilari ---
    def add_client(self, client_id: str, phone: str, balance: int = 0, birth: date | None = None, chat_id: str = ""):
        self.clients[client_id] = BillzClient(client_id, "Ism", "Familiya", [phone], birth, "female", chat_id, balance)
        self.balances[client_id] = balance

    def order(
        self,
        client_id: str,
        order_id: str,
        total: int,
        at: datetime,
        *,
        earned: int = 0,
        spent: int = 0,
        discount: int = 0,
        order_type: str = "SALE",
        parent: str = "",
    ) -> None:
        """Kassadagi chek: Billz o'z balansini o'zgartiradi va hisobotga qator qo'shadi."""
        self.rows.append(TransactionRow(order_id, order_id, client_id, order_type, total, discount, "", ""))
        self.orders[order_id] = OrderDetail(
            id=order_id,
            order_type=order_type,
            customer_id=client_id,
            parent_id=parent,
            created_at=at,
            total=total,
            cashback_earned=earned,
            cashback_spent=spent,
            paid=total - spent,
            items=[OrderItem("Ko'ylak", 1, total, total)],
        )
        self.balances[client_id] = max(0, self.balances.get(client_id, 0) - spent + earned)
