"""Offers, the cheapest shopping plan, orders between stalls and suppliers, and what both think of each other."""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import combinations

from . import market, stock
from .db import writing
from .text import Problem, rupees

MOST = 12  # suppliers that are combined in a plan; twice as many would take 4000 times as long


# ---------- suppliers and their offers ----------
def ratings(db: sqlite3.Connection, role: str) -> dict[int, dict]:
    """Stars of all suppliers or stalls. Only the other side of a delivered order can give them."""
    rows = db.execute(f"SELECT o.{role} AS id, COUNT(*) AS count, AVG(r.stars) AS stars FROM review r JOIN orders o ON o.id = r.orders "
                      f"WHERE r.author = ? GROUP BY o.{role}", (other(role),))
    return {row["id"]: {"count": row["count"], "stars": row["stars"]} for row in rows}


def other(role: str) -> str:
    return "stall" if role == "supplier" else "supplier"


def fair(rating: dict | None, average: float) -> float:
    """For sorting. With few reviews it stays near the average, so that one friend is not enough for the top."""
    count, stars = (rating["count"], rating["stars"]) if rating else (0, 0.0)
    return (3 * average + count * stars) / (3 + count)


def suppliers(db: sqlite3.Connection, city: int | None = None, category: str | None = None) -> list[dict]:
    """Best first. `goods` are the names of what they sell."""
    rows = db.execute("""
        SELECT a.*, c.name AS city_name FROM account a JOIN city c ON c.id = a.city
        WHERE a.role = 'supplier' AND (:city IS NULL OR a.city = :city)
          AND (:category IS NULL OR EXISTS (SELECT 1 FROM offer o JOIN item i ON i.id = o.item WHERE o.supplier = a.id AND i.category = :category))""",
        {"city": city, "category": category}).fetchall()
    goods = defaultdict(list)
    for row in db.execute("SELECT o.supplier, i.name FROM offer o JOIN item i ON i.id = o.item ORDER BY i.id"):
        goods[row["supplier"]].append(row["name"])
    stars = ratings(db, "supplier")
    average = sum(r["stars"] * r["count"] for r in stars.values()) / sum(r["count"] for r in stars.values()) if stars else 0.0
    return sorted(({**dict(row), "goods": goods[row["id"]], "rating": stars.get(row["id"])} for row in rows),
                  key=lambda s: (-fair(s["rating"], average), s["name"].lower()))


def offers(db: sqlite3.Connection, supplier: int, city: int, today: date) -> list[dict]:
    """What a supplier sells, next to the wholesale price in the city."""
    usual = market.usual(db, city, today)
    rows = db.execute("SELECT i.*, o.price FROM offer o JOIN item i ON i.id = o.item WHERE o.supplier = ? ORDER BY i.id", (supplier,))
    return [{**dict(row), "usual": usual.get(row["id"]), "above": market.percent(usual.get(row["id"]), row["price"])} for row in rows]


def sellers(db: sqlite3.Connection, item: int, city: int) -> list[sqlite3.Row]:
    """Who sells an item in a city, cheapest first."""
    return db.execute("SELECT a.id, a.name, a.area, a.fee, a.min_order, o.price FROM offer o JOIN account a ON a.id = o.supplier "
                      "WHERE o.item = ? AND a.city = ? ORDER BY o.price, a.name", (item, city)).fetchall()


def set_offers(db: sqlite3.Connection, supplier: int, prices: dict[int, float | None]) -> None:
    """A price of None takes an item off the list."""
    if any(price is not None and not price > 0 for price in prices.values()):
        raise Problem("Prices have to be more than zero.")
    with writing(db):
        db.executemany("DELETE FROM offer WHERE supplier = ? AND item = ?", [(supplier, item) for item, price in prices.items() if price is None])
        db.executemany("INSERT INTO offer (supplier, item, price) VALUES (?, ?, ?) ON CONFLICT (supplier, item) DO UPDATE SET price = excluded.price",
                       [(supplier, item, round(price, 2)) for item, price in prices.items() if price is not None])


# ---------- the cheapest plan ----------
@dataclass
class Part:
    supplier: dict
    lines: dict[int, tuple[float, float]] = field(default_factory=dict)  # item: (amount, price)

    @property
    def goods(self) -> float:
        return round(sum(amount * price for amount, price in self.lines.values()), 2)

    @property
    def total(self) -> float:
        return self.goods + self.supplier["fee"]

    @property
    def missing(self) -> float:
        """What is still needed for the smallest order of this supplier."""
        return max(0.0, round(self.supplier["min_order"] - self.goods, 2))


@dataclass
class Plan:
    parts: list[Part] = field(default_factory=list)
    nobody: list[int] = field(default_factory=list)  # items that nobody sells
    alone: Part | None = None  # the cheapest supplier who can deliver everything alone, to compare with

    @property
    def total(self) -> float:
        return round(sum(part.total for part in self.parts), 2)


def plan(needs: dict[int, float], suppliers: list[dict]) -> Plan:
    """Who to buy from, so that goods and deliveries together cost least. Tries every combination of suppliers.

    suppliers: dictionaries with id, fee, min_order and prices ({item: price}).
    """
    useful = sorted((s for s in suppliers if any(item in s["prices"] for item in needs)), key=lambda s: -sum(item in s["prices"] for item in needs))[:MOST]
    sellers = {item: sorted((n for n, s in enumerate(useful) if item in s["prices"]), key=lambda n, item=item: useful[n]["prices"][item]) for item in needs}  # cheapest first
    wanted = [item for item in needs if sellers[item]]
    best, best_rank = Plan(nobody=[item for item in needs if not sellers[item]]), None
    for size in range(1, len(useful) + 1):
        for chosen in combinations(range(len(useful)), size):
            seller = {item: n for item in wanted if (n := next((n for n in sellers[item] if n in chosen), None)) is not None}
            if len(set(seller.values())) < size:
                continue  # the same without the ones that get nothing was tried already
            left_out = len(wanted) - len(seller)
            least = sum(needs[item] * useful[n]["prices"][item] for item, n in seller.items()) + sum(useful[n]["fee"] for n in chosen)
            if best_rank and (left_out, 0, least) >= best_rank:
                continue
            parts = {n: Part(useful[n]) for n in chosen}
            for item, n in seller.items():
                parts[n].lines[item] = (needs[item], useful[n]["prices"][item])
            found = list(parts.values())
            if any(part.missing for part in found):
                _reach_smallest(found)
            rank = (left_out, sum(part.missing > 0 for part in found), sum(part.total for part in found))
            if best_rank is None or rank < best_rank:
                best.parts, best_rank = found, rank
                if size == 1 and rank[:2] == (0, 0):
                    best.alone = found[0]
    return best


def _reach_smallest(parts: list[Part]) -> None:
    """Moves goods to suppliers whose smallest order is not reached yet, if the others can do without them."""
    for poor in parts:
        moves = []
        for rich in parts:
            for item, (amount, price) in rich.lines.items():
                here = poor.supplier["prices"].get(item)
                if rich is not poor and here is not None:
                    moves.append(((here - price) / here, item, rich, amount * price, (amount, here)))
        moved = []
        for _, item, rich, value, line in sorted(moves, key=lambda move: move[:2]):
            if not poor.missing:
                break
            if not rich.missing and rich.goods - value >= rich.supplier["min_order"] and len(rich.lines) > 1:
                moved.append((item, rich, rich.lines.pop(item)))
                poor.lines[item] = line
        if poor.missing:  # not enough: everything back
            for item, rich, line in moved:
                del poor.lines[item]
                rich.lines[item] = line


def plan_for(db: sqlite3.Connection, stall: sqlite3.Row, needs: dict[int, float]) -> Plan:
    """Only suppliers from the same city are asked."""
    near = [dict(row) for row in db.execute("SELECT * FROM account WHERE role = 'supplier' AND city = ?", (stall["city"],))]
    for supplier in near:
        supplier["prices"] = {row["item"]: row["price"] for row in db.execute("SELECT item, price FROM offer WHERE supplier = ?", (supplier["id"],))}
    return plan(needs, near)


# ---------- orders ----------
# who may do what: action → (role, states it is possible in, new state)
STEPS = {
    "confirm": ("supplier", ("pending",), "confirmed"),
    "decline": ("supplier", ("pending", "confirmed"), "declined"),
    "cancel": ("stall", ("pending", "confirmed"), "cancelled"),
    "arrived": ("stall", ("pending", "confirmed"), "delivered"),
}
TOTAL = "(SELECT SUM(amount * price) FROM line WHERE orders = o.id) + o.fee"


def order(db: sqlite3.Connection, stall: int, supplier: int, amounts: dict[int, float], day: date, note: str = "", seen: dict[int, float] | None = None) -> int:
    """Sends an order. seen: the prices that were on the page, because they can change while somebody is choosing."""
    if not amounts or any(not amount > 0 for amount in amounts.values()):
        raise Problem("Choose at least one item with an amount.")
    with writing(db):
        seller = db.execute("SELECT * FROM account WHERE id = ? AND role = 'supplier'", (supplier,)).fetchone()
        if seller is None:
            raise Problem("There is no such supplier.")
        prices = {row["item"]: row["price"] for row in db.execute("SELECT item, price FROM offer WHERE supplier = ?", (supplier,))}
        if any(item not in prices for item in amounts):
            raise Problem(f"{seller['name']} does not sell all of this any more. Look at the offers again.")
        if seen is not None and any(abs(seen.get(item, 0) - prices[item]) > 0.005 for item in amounts):
            raise Problem(f"{seller['name']} has changed prices in the meantime. Nothing was ordered, please look at the new ones.")
        goods = sum(amount * prices[item] for item, amount in amounts.items())
        if goods < seller["min_order"] - 0.005:
            raise Problem(f"{seller['name']} delivers from {rupees(seller['min_order'])}. This order is only {rupees(goods)}.")
        new = db.execute("INSERT INTO orders (stall, supplier, note, fee, day) VALUES (?, ?, ?, ?, ?)", (stall, supplier, note[:300], seller["fee"], day.isoformat())).lastrowid
        db.executemany("INSERT INTO line (orders, item, amount, price) VALUES (?, ?, ?, ?)", [(new, item, amount, prices[item]) for item, amount in amounts.items()])
    return new


def orders(db: sqlite3.Connection, me: sqlite3.Row, states: Iterable[str] = (), limit: int = 100) -> list[dict]:
    """The orders of one side, newest first, with the name of the other side."""
    states = list(states)
    chosen = f"AND o.state IN ({', '.join('?' * len(states))})" if states else ""
    found = [dict(row, goods=[]) for row in db.execute(f"""
        SELECT o.*, a.name AS other, a.area AS other_area, {TOTAL} AS total, EXISTS (SELECT 1 FROM review WHERE orders = o.id AND author = ?) AS reviewed
        FROM orders o JOIN account a ON a.id = o.{other(me['role'])}
        WHERE o.{me['role']} = ? {chosen} ORDER BY o.id DESC LIMIT ?""", (me["role"], me["id"], *states, limit))]
    numbers = {row["id"]: row for row in found}
    for line in db.execute(f"SELECT l.orders, i.name FROM line l JOIN item i ON i.id = l.item WHERE l.orders IN ({', '.join('?' * len(numbers))}) ORDER BY i.id", list(numbers)):
        numbers[line["orders"]]["goods"].append(line["name"])
    return found


def one_order(db: sqlite3.Connection, me: sqlite3.Row, number: int) -> dict | None:
    """Only for the two sides of the order."""
    row = db.execute(f"SELECT * FROM orders WHERE id = ? AND {me['role']} = ?", (number, me["id"])).fetchone()
    if row is None:
        return None
    side = "SELECT a.*, c.name AS city_name FROM account a JOIN city c ON c.id = a.city WHERE a.id = ?"
    lines = [dict(line) for line in db.execute("SELECT i.name, i.hindi, i.unit, l.* FROM line l JOIN item i ON i.id = l.item WHERE l.orders = ? ORDER BY i.id", (number,))]
    goods = sum(line["amount"] * line["price"] for line in lines)
    return {**dict(row), "lines": lines, "goods": goods, "total": goods + row["fee"],
            "stall": db.execute(side, (row["stall"],)).fetchone(), "supplier": db.execute(side, (row["supplier"],)).fetchone(),
            "reviews": {r["author"]: r for r in db.execute("SELECT * FROM review WHERE orders = ?", (number,))}}


def step(db: sqlite3.Connection, me: sqlite3.Row, number: int, action: str, day: date) -> None:
    """Moves an order on. Two clicks at once cannot deliver the same goods twice: the state is changed only from where it was."""
    if action == "paid" and me["role"] == "supplier":
        with writing(db):
            done = db.execute("UPDATE orders SET paid = ? WHERE id = ? AND supplier = ? AND state = 'delivered' AND paid IS NULL", (day.isoformat(), number, me["id"]))
        if not done.rowcount:
            raise Problem("This order cannot be marked as paid.")
        return
    role, before, after = STEPS.get(action, (None, (), None))
    if role != me["role"]:
        raise Problem("You cannot do this with this order.")
    with writing(db):
        done = db.execute(f"UPDATE orders SET state = ?, delivered = ? WHERE id = ? AND {role} = ? AND state IN ({', '.join('?' * len(before))})",
                          (after, day.isoformat() if after == "delivered" else None, number, me["id"], *before))
        if not done.rowcount:
            raise Problem("This order has changed in the meantime. Look at it again.")
        if after == "delivered":
            stock.arrive(db, me["id"], db.execute("SELECT * FROM line WHERE orders = ?", (number,)).fetchall(), day)


def owed(db: sqlite3.Connection, me: sqlite3.Row) -> float:
    """Rupees of what has arrived and is not paid yet."""
    return db.execute(f"SELECT COALESCE(SUM({TOTAL}), 0) FROM orders o WHERE o.{me['role']} = ? AND o.state = 'delivered' AND o.paid IS NULL", (me["id"],)).fetchone()[0]


def turnover(db: sqlite3.Connection, me: sqlite3.Row, today: date, days: int = 30) -> float:
    """Rupees of all orders that arrived in the last days, deliveries included."""
    start = (today - timedelta(days=days)).isoformat()
    return db.execute(f"SELECT COALESCE(SUM({TOTAL}), 0) FROM orders o WHERE o.{me['role']} = ? AND o.delivered > ?", (me["id"], start)).fetchone()[0]


# ---------- reviews ----------
def review(db: sqlite3.Connection, me: sqlite3.Row, number: int, stars: int, text: str, day: date) -> None:
    if stars not in range(1, 6):
        raise Problem("Choose one to five stars.")
    found = db.execute(f"SELECT state FROM orders WHERE id = ? AND {me['role']} = ?", (number, me["id"])).fetchone()
    if found is None or found["state"] != "delivered":
        raise Problem("You can rate an order after it has arrived.")
    with writing(db):
        db.execute("INSERT INTO review (orders, author, stars, text, day) VALUES (?, ?, ?, ?, ?) "
                   "ON CONFLICT (orders, author) DO UPDATE SET stars = excluded.stars, text = excluded.text, day = excluded.day",
                   (number, me["role"], stars, text.strip()[:500], day.isoformat()))


def reviews(db: sqlite3.Connection, account: int, role: str) -> list[sqlite3.Row]:
    """What the other side wrote about this account, newest first."""
    return db.execute(f"SELECT r.*, a.name FROM review r JOIN orders o ON o.id = r.orders JOIN account a ON a.id = o.{other(role)} "
                      f"WHERE o.{role} = ? AND r.author = ? ORDER BY r.day DESC, r.orders DESC", (account, other(role))).fetchall()


def customer(db: sqlite3.Connection, stall: int) -> dict:
    """What a supplier should know before confirming: facts, not opinions."""
    row = db.execute("SELECT COUNT(*) AS delivered, COALESCE(SUM(paid IS NOT NULL), 0) AS paid, AVG(julianday(paid) - julianday(delivered)) AS days "
                     "FROM orders WHERE stall = ? AND state = 'delivered'", (stall,)).fetchone()
    return {**dict(row), "rating": ratings(db, "stall").get(stall)}
