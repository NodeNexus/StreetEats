from datetime import date

import pytest

from streeteats.text import amount, change, day, number, rupees


@pytest.mark.parametrize("value, written", [
    (0, "₹0"), (7, "₹7"), (999, "₹999"), (1000, "₹1,000"), (12345, "₹12,345"), (123456.5, "₹1,23,456.50"), (10000000, "₹1,00,00,000"),
    (0.1 + 0.2, "₹0.30"), (99.999, "₹100"), (-1250, "−₹1,250"), (None, "–")])
def test_rupees(value, written):
    assert rupees(value) == written


@pytest.mark.parametrize("text, value", [
    ("1.5", 1.5), ("1,5", 1.5), (" 12 ", 12), ("₹1,500", 1500), ("1,50,000", 150000), ("1,234.50", 1234.5), (".5", 0.5), ("0", 0),
    ("abc", None), ("", None), ("1.2.3", None), ("nan", None), ("inf", None), ("1e9", None), ("5 kg", None)])
def test_number(text, value):
    assert number(text) == value


def test_amount():
    assert [amount(1, "bundle"), amount(3, "bundle"), amount(0.25, "kg"), amount(7.5, "litre"), amount(1, "litre"), amount(2.004, "pack")] == \
        ["1 bundle", "3 bundles", "0.25 kg", "7.5 litres", "1 litre", "2 packs"]


def test_day_and_change():
    assert [day("2026-12-05", date(2026, 12, 27)), day("2025-12-05", date(2026, 12, 27)), day(None)] == ["5 Dec", "5 Dec 2025", "–"]
    assert [change(12), change(-7), change(0), change(None)] == ["+12 %", "−7 %", "±0 %", "–"]
