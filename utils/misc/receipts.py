"""Billz'dan kelgan xarid haqida mijozga xabar matni. Barcha so'zlar locales'dan."""

from collections.abc import Callable

from utils.db_api.repositories.purchases import ItemData
from utils.misc.formatting import esc, money

Translate = Callable[..., str]


def items_text(t: Translate, items: list[ItemData]) -> str:
    lines = []
    for item in items:
        if item.quantity == 1:
            lines.append(t("receipt.item_single", name=esc(item.name), amount=money(item.amount)))
        else:
            lines.append(
                t(
                    "receipt.item_multi",
                    name=esc(item.name),
                    quantity=item.quantity,
                    price=money(item.price),
                    amount=money(item.amount),
                )
            )
    return "\n".join(lines) if lines else t("receipt.no_items")


def customer_receipt(
    t: Translate, items: list[ItemData], total: int, cashback_used: int, paid: int, cashback_earned: int, balance: int
) -> str:
    lines = [t("receipt.total", amount=money(total))]
    if cashback_used:
        lines.append(t("receipt.cashback_used", amount=money(cashback_used)))
    lines.append(t("receipt.paid", amount=money(paid)))
    if cashback_earned:
        lines.append(t("receipt.cashback_earned", amount=money(cashback_earned)))
    amounts = "\n".join(lines)
    return t("receipt.customer", items=items_text(t, items), amounts=amounts, balance=money(balance))


def return_receipt(t: Translate, items: list[ItemData], total: int, taken: int, refunded: int, balance: int) -> str:
    return t(
        "receipt.return",
        items=items_text(t, items),
        total=money(total),
        taken=money(taken),
        refunded=money(refunded),
        balance=money(balance),
    )
