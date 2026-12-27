"""How numbers, amounts and days are written and read."""
from __future__ import annotations

import math
import re
from datetime import date


class Problem(ValueError):
    """Something that people can put right themselves. The text is shown to them."""


MANY = {"litre": "litres", "bundle": "bundles", "pack": "packs"}


def rupees(value: float | None) -> str:
    """123456.5 → "₹1,23,456.50", the Indian way. Paise only if there are any."""
    if value is None:
        return "–"
    whole, paise = divmod(round(abs(value) * 100), 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    groups = re.findall(r"\d{1,2}(?=(?:\d\d)*$)", head)
    return ("−" if value < 0 else "") + "₹" + ",".join([*groups, tail]) + (f".{paise:02d}" if paise else "")


def amount(value: float, unit: str) -> str:
    value = round(value, 2)
    return f"{value:g} {unit if value == 1 else MANY.get(unit, unit)}"


def day(text: str | None, today: date | None = None) -> str:
    """"2026-12-27" → "27 Dec". The year only if it is another one."""
    if not text:
        return "–"
    found = date.fromisoformat(text)
    return f"{found.day} {found:%b}" + ("" if found.year == (today or date.today()).year else f" {found.year}")


def change(percent: int | None) -> str:
    """12 → "+12 %"."""
    return "–" if percent is None else f"{'+' if percent > 0 else '−' if percent < 0 else '±'}{abs(percent)} %"


def number(text: str) -> float | None:
    """Reads "1.5", "1,5", "1,500" and "₹1,50,000". None if it is no number."""
    cleaned = re.sub(r"[₹\s]", "", text)
    if re.fullmatch(r"\d{1,3}(,\d{2})*,\d{3}(\.\d+)?", cleaned):
        cleaned = cleaned.replace(",", "")
    try:
        value = float(cleaned.replace(",", "."))
    except ValueError:
        return None
    return value if math.isfinite(value) and abs(value) < 10_000_000 else None
