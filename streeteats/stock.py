"""What a stall has, how fast it goes, and what is running low."""
from __future__ import annotations

import math
import sqlite3
from datetime import date, timedelta

from . import market
from .db import writing
from .text import Problem

OBSERVED = 14  # full days that are looked at to see how much is used
SIGN = {"used": -1, "wasted": -1, "bought": 1}


def listing(db: sqlite3.Connection, stall: sqlite3.Row, today: date) -> list[dict]:
    """Everything the stall keeps, with what is on its way, how long it lasts and what it is worth."""
    rows = db.execute("""
        SELECT i.*, s.amount, s.low, s.full,
               (SELECT COALESCE(SUM(l.amount), 0) FROM line l JOIN orders o ON o.id = l.orders
                WHERE o.stall = s.stall AND l.item = s.item AND o.state IN ('pending', 'confirmed')) AS coming,
               (SELECT -SUM(change) FROM movement WHERE stall = s.stall AND item = s.item AND reason IN ('used', 'wasted') AND day >= :start AND day < :today) AS gone,
               (SELECT COALESCE(-SUM(change), 0) FROM movement WHERE stall = s.stall AND item = s.item AND reason = 'wasted' AND day >= :start) AS wasted,
               (SELECT MIN(day) FROM movement WHERE stall = s.stall AND item = s.item) AS since,
               (SELECT price FROM movement WHERE stall = s.stall AND item = s.item AND price IS NOT NULL ORDER BY day DESC, id DESC LIMIT 1) AS paid
        FROM stock s JOIN item i ON i.id = s.item WHERE s.stall = :stall ORDER BY i.id""",
        {"stall": stall["id"], "start": (today - timedelta(days=OBSERVED)).isoformat(), "today": today.isoformat()}).fetchall()
    prices = market.usual(db, stall["city"], today)
    found = []
    for row in rows:
        days = min(OBSERVED, (today - date.fromisoformat(row["since"])).days) if row["since"] else 0
        a_day = (row["gone"] or 0) / days if days else 0
        price = row["paid"] or prices.get(row["id"])
        found.append({**dict(row), "a_day": a_day, "lasts": row["amount"] / a_day if a_day else None,
                      "state": "empty" if row["amount"] == 0 else "low" if row["amount"] <= row["low"] else "fine",
                      "value": None if price is None else row["amount"] * price, "lost": None if price is None else row["wasted"] * price})
    return found


def needs(rows: list[dict]) -> dict[int, float]:
    """What to buy: everything that is low gets filled up. What is already on its way counts."""
    found = {}
    for row in rows:
        have = row["amount"] + row["coming"]
        if have <= row["low"] and have < row["full"]:
            found[row["id"]] = whole(row["full"] - have, row["unit"])
    return found


def whole(amount: float, unit: str) -> float:
    """Bundles and packs are not split, the rest is bought in steps of half a kilo or litre."""
    step = 1 if unit in ("bundle", "pack") else 0.5
    return max(step, math.ceil(round(amount / step, 6)) * step)


def history(db: sqlite3.Connection, stall: int, limit: int = 15) -> list[sqlite3.Row]:
    return db.execute("SELECT m.*, i.name, i.unit FROM movement m JOIN item i ON i.id = m.item WHERE m.stall = ? ORDER BY m.day DESC, m.id DESC LIMIT ?",
                      (stall, limit)).fetchall()


def paid(db: sqlite3.Connection, stall: int, item: int, start: date) -> list[dict]:
    """What the stall paid for one unit, day by day."""
    rows = db.execute("SELECT day, AVG(price) AS price FROM movement WHERE stall = ? AND item = ? AND price IS NOT NULL AND day >= ? GROUP BY day ORDER BY day",
                      (stall, item, start.isoformat()))
    return [dict(row) for row in rows]


# ---------- changes ----------
def _amount(db: sqlite3.Connection, stall: int, item: int) -> float:
    row = db.execute("SELECT amount FROM stock WHERE stall = ? AND item = ?", (stall, item)).fetchone()
    if row is None:
        raise Problem("This item is not in your stock.")
    return row["amount"]


def _set(db: sqlite3.Connection, stall: int, item: int, before: float, after: float, reason: str, day: date, price: float | None = None) -> None:
    after = round(after, 3)
    db.execute("UPDATE stock SET amount = ? WHERE stall = ? AND item = ?", (after, stall, item))
    db.execute("INSERT INTO movement (stall, item, day, change, reason, price) VALUES (?, ?, ?, ?, ?, ?)",
               (stall, item, day.isoformat(), round(after - before, 3), reason, price))


def change(db: sqlite3.Connection, stall: int, item: int, amount: float, reason: str, day: date, price: float | None = None) -> None:
    """Used, thrown away or bought. It cannot go below zero."""
    if reason not in SIGN:
        raise Problem("Choose used, thrown away or bought.")
    if not amount > 0 or (price is not None and not price > 0):
        raise Problem("Amount and price have to be more than zero.")
    with writing(db):
        have = _amount(db, stall, item)
        after = have + SIGN[reason] * amount
        if after < -0.0005:
            raise Problem(f"There is only {have:g} left. If that is wrong, count again and correct it.")
        _set(db, stall, item, have, max(0.0, after), reason, day, price if reason == "bought" else None)


def count(db: sqlite3.Connection, stall: int, left: dict[int, float], day: date, reason: str = "counted") -> int:
    """The real amounts. With the reason "used", what is missing was used today; without, it was a mistake in the list."""
    if any(amount < 0 for amount in left.values()):
        raise Problem("An amount cannot be below zero.")
    changed = 0
    with writing(db):
        for item, amount in left.items():
            have = _amount(db, stall, item)
            if round(amount, 3) != have:
                _set(db, stall, item, have, amount, reason if amount < have else "counted", day)
                changed += 1
    return changed


def keep(db: sqlite3.Connection, stall: int, item: int, low: float, full: float) -> None:
    """Starts to keep an item, or changes when to warn and how much to buy."""
    if not 0 <= low <= full or not full > 0:
        raise Problem("“Fill up to” has to be at least as much as “warn at”, and more than zero.")
    if db.execute("SELECT 1 FROM item WHERE id = ?", (item,)).fetchone() is None:
        raise Problem("There is no such item.")
    with writing(db):
        db.execute("INSERT INTO stock (stall, item, amount, low, full) VALUES (?, ?, 0, ?, ?) "
                   "ON CONFLICT (stall, item) DO UPDATE SET low = excluded.low, full = excluded.full", (stall, item, low, full))


def drop(db: sqlite3.Connection, stall: int, item: int) -> None:
    with writing(db):
        db.execute("DELETE FROM stock WHERE stall = ? AND item = ?", (stall, item))


def arrive(db: sqlite3.Connection, stall: int, lines: list[sqlite3.Row], day: date) -> None:
    """The goods of an order. Is called inside the change of the order, so that both happen or none."""
    for line in lines:
        db.execute("INSERT INTO stock (stall, item, amount, low, full) VALUES (?, ?, 0, 0, ?) ON CONFLICT (stall, item) DO NOTHING",
                   (stall, line["item"], line["amount"]))
        have = _amount(db, stall, line["item"])
        _set(db, stall, line["item"], have, have + line["amount"], "delivered", day, line["price"])
