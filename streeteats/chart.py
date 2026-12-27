"""The price of an item over time, as numbers for an SVG picture. The page needs no program for charts."""
from __future__ import annotations

import math
from datetime import date, timedelta

from .text import day, rupees

HEIGHT, LEFT, RIGHT, TOP, BOTTOM = 250, 50, 12, 12, 26
GAP = 4  # days without a price that are still one line, for Sundays and holidays


def ticks(top: float) -> list[float]:
    """Round numbers from 0 to at least `top`."""
    rough = top / 4
    power = 10 ** math.floor(math.log10(rough))
    step = next(n * power for n in (1, 2, 2.5, 5, 10) if n * power >= rough * 0.999)
    return [round(i * step, 6) for i in range(math.ceil(top / step - 1e-9) + 1)]


def picture(prices: list[dict], paid: list[dict], start: date, end: date, width: int) -> dict | None:
    """prices: day, low, usual, high. paid: day, price. None if there is nothing to show."""
    if not prices and not paid:
        return None
    marks = ticks(max([p["high"] for p in prices] + [p["price"] for p in paid]))
    days = max(1, (end - start).days)

    def x(text: str) -> float:
        return round(LEFT + (date.fromisoformat(text) - start).days / days * (width - LEFT - RIGHT), 1)

    def y(value: float) -> float:
        return round(TOP + (1 - value / marks[-1]) * (HEIGHT - TOP - BOTTOM), 1)

    parts: list[list[dict]] = []
    for price in prices:
        if parts and (date.fromisoformat(price["day"]) - date.fromisoformat(parts[-1][-1]["day"])).days <= GAP:
            parts[-1].append(price)
        else:
            parts.append([price])

    def path(points: list[tuple[float, float]]) -> str:
        return "M" + "L".join(f"{px},{py}" for px, py in points)

    line = "".join(path([(x(p["day"]), y(p["usual"])) for p in part]) for part in parts if len(part) > 1)
    band = "".join(path([(x(p["day"]), y(p["high"])) for p in part] + [(x(p["day"]), y(p["low"])) for p in reversed(part)]) + "Z" for part in parts if len(part) > 1)
    step = 30 if days > 60 else 14 if days > 31 and width > 500 else 10 if days > 14 else 7
    return {
        "width": width, "height": HEIGHT, "left": LEFT, "right": width - RIGHT, "bottom": HEIGHT - BOTTOM, "top": TOP, "line": line, "band": band,
        "marks": [{"y": y(mark), "text": rupees(mark)} for mark in marks],
        "days": [{"x": x(d.isoformat()), "text": day(d.isoformat(), end)} for d in (end - timedelta(days=n) for n in range(0, days + 1, step))],
        "last": {"x": x(prices[-1]["day"]), "y": y(prices[-1]["usual"])} if prices else None,
        "paid": [{"x": x(p["day"]), "y": y(p["price"])} for p in paid],
        "points": [{"x": x(p["day"]), "y": y(p["usual"]), "day": day(p["day"], end), "usual": rupees(p["usual"]), "range": f"{rupees(p['low'])} to {rupees(p['high'])}",
                    "paid": next((rupees(b["price"]) for b in paid if b["day"] == p["day"]), None)} for p in prices],
    }
