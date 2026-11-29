import pytest

pytest.importorskip("sqlalchemy")

from utils.db_api.repositories.purchases import ItemData  # noqa: E402
from utils.misc.i18n import Translator  # noqa: E402
from utils.misc.receipts import customer_receipt  # noqa: E402


def test_zero_cashback_lines_hidden():
    t = Translator().bind("uz")
    items = [ItemData(name="Kofta", quantity=1, price=125_000, amount=125_000)]
    text = customer_receipt(t, items, 125_000, 0, 125_000, 0, 0)
    assert "cashback qo'shildi" not in text and "Ishlatilgan" not in text


def test_cashback_lines_shown_when_present():
    t = Translator().bind("uz")
    items = [ItemData(name="Kofta", quantity=1, price=125_000, amount=125_000)]
    text = customer_receipt(t, items, 125_000, 1_000, 124_000, 3_720, 3_720)
    assert "+3 720 so'm" in text
    assert "Ishlatilgan cashback: 1 000 so'm" in text
