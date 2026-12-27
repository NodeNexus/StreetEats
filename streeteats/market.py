"""Wholesale prices: how they are, how they changed, and where they come from."""
from __future__ import annotations

import json
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from statistics import median

from .db import writing
from .text import Problem

# Ministry of Agriculture and Farmers Welfare: "Current Daily Price of Various Commodities from Various Markets (Mandi)" has today,
# "Variety-wise Daily Market Prices Data of Commodity" has all days until yesterday
API = "https://api.data.gov.in/resource/"
NOW, ARCHIVE = "9ef84268-d588-465a-a308-a864a43d0070", "35985678-0d79-46b4-9ed6-6f13308a1d24"
FIRST = 14  # days that are fetched the first time
QUINTAL = 100  # the prices there are for 100 kg, only leafy greens are often counted in bundles
MOVED = 15  # percent in a week that are worth a message
RECENT = 7  # days after which a price is called old


# ---------- stored prices ----------
def overview(db: sqlite3.Connection, city: int, today: date) -> list[dict]:
    """Every item with a price in this city: the newest price, the change within a week and the cheapest city."""
    rows = db.execute("""
        SELECT i.id, i.name, i.hindi, i.category, i.unit, p.day, p.low, p.usual, p.high, p.source,
               (SELECT b.usual FROM price b WHERE b.item = p.item AND b.city = p.city
                AND b.day BETWEEN date(p.day, '-14 days') AND date(p.day, '-7 days') ORDER BY b.day DESC LIMIT 1) AS before
        FROM item i JOIN price p ON p.item = i.id AND p.city = :city
        WHERE p.day = (SELECT MAX(day) FROM price WHERE item = i.id AND city = :city AND day <= :today)
        ORDER BY i.id""", {"city": city, "today": today.isoformat()}).fetchall()
    elsewhere = defaultdict(list)
    for row in _newest(db, today):
        elsewhere[row["item"]].append(row)
    found = []
    for row in rows:
        others = elsewhere[row["id"]]
        found.append({**dict(row), "change": percent(row["before"], row["usual"]),
                      "old": (today - date.fromisoformat(row["day"])).days > RECENT,
                      "cheapest": dict(others[0]) if len(others) > 1 else None})
    return found


def moved(rows: list[dict], items: Iterable[int]) -> list[dict]:
    """The ones of these items whose price changed a lot, the largest change first."""
    wanted = set(items)
    found = [row for row in rows if row["id"] in wanted and not row["old"] and row["change"] is not None and abs(row["change"]) >= MOVED]
    return sorted(found, key=lambda row: -abs(row["change"]))


def _newest(db: sqlite3.Connection, today: date, item: int | None = None) -> list[sqlite3.Row]:
    """The newest price of each item in each city, not older than a week, cheapest first."""
    return db.execute("""
        SELECT p.item, p.city, c.name, p.usual, MAX(p.day) AS day FROM price p JOIN city c ON c.id = p.city
        WHERE p.day BETWEEN :start AND :today AND (:item IS NULL OR p.item = :item)
        GROUP BY p.item, p.city ORDER BY p.usual, c.name""",
        {"start": (today - timedelta(days=RECENT)).isoformat(), "today": today.isoformat(), "item": item}).fetchall()


def cities(db: sqlite3.Connection, item: int, today: date) -> list[dict]:
    return [dict(row) for row in _newest(db, today, item)]


def series(db: sqlite3.Connection, item: int, city: int, today: date, days: int) -> list[dict]:
    rows = db.execute("SELECT day, low, usual, high, source FROM price WHERE item = ? AND city = ? AND day BETWEEN ? AND ? ORDER BY day",
                      (item, city, (today - timedelta(days=days)).isoformat(), today.isoformat()))
    return [dict(row) for row in rows]


def usual(db: sqlite3.Connection, city: int, today: date) -> dict[int, float]:
    """The newest price of every item in this city, if it is not older than a week."""
    return {row["item"]: row["usual"] for row in _newest(db, today) if row["city"] == city}


def percent(before: float | None, now: float) -> int | None:
    return None if not before else round(100 * (now - before) / before)


# ---------- prices from people ----------
def report(db: sqlite3.Connection, account: sqlite3.Row, item: int, price: float, day: date) -> None:
    """What somebody paid at the market today. The one in the middle counts, and official prices always win."""
    if not price > 0:
        raise Problem("A price has to be more than zero.")
    if db.execute("SELECT 1 FROM item WHERE id = ?", (item,)).fetchone() is None:
        raise Problem("There is no such item.")
    place = (item, account["city"], day.isoformat())
    with writing(db):
        db.execute("INSERT OR REPLACE INTO report (item, city, day, account, price) VALUES (?, ?, ?, ?, ?)", (*place, account["id"], round(price, 2)))
        if db.execute("SELECT 1 FROM price WHERE item = ? AND city = ? AND day = ? AND source = 'market'", place).fetchone():
            return
        told = [row["price"] for row in db.execute("SELECT price FROM report WHERE item = ? AND city = ? AND day = ?", place)]
        db.execute("INSERT OR REPLACE INTO price (item, city, day, low, usual, high, source) VALUES (?, ?, ?, ?, ?, ?, 'people')",
                   (*place, min(told), round(median(told), 2), max(told)))


# ---------- prices from the government ----------
def ask(resource: str, query: dict) -> dict:
    request = urllib.request.Request(f"{API}{resource}?{urllib.parse.urlencode(query)}", headers={"User-Agent": "Mozilla/5.0 (StreetEats)"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as error:
        reason = "refused the key" if error.code in (401, 403) else "is busy" if error.code == 429 else f"answered with error {error.code}"
        raise Problem(f"data.gov.in {reason}. Try again later or check DATA_GOV_IN_KEY.") from None
    except (OSError, ValueError):
        raise Problem("data.gov.in cannot be reached. Try again later.") from None


def fetch(key: str, resource: str, filters: dict, since: str | None = None, ask: Callable[[str, dict], dict] = ask) -> list[dict]:
    """All rows for a question, page by page: a key of your own gives many at once, the public sample key ten.

    since: for rows that come newest first, the day from which on they are wanted.
    """
    rows: list[dict] = []
    while True:
        try:
            answer = ask(resource, {"api-key": key, "format": "json", "limit": 1000, "offset": len(rows), **filters})
        except Problem:
            if rows and since:
                return rows  # the newest ones are better than nothing
            raise
        records = answer.get("records")
        if not isinstance(records, list):
            raise Problem(f"data.gov.in said: {answer.get('error') or answer.get('message') or 'nothing useful'}")
        rows += [{name.lower(): value for name, value in row.items()} for row in records]
        if not records or len(rows) >= int(answer.get("total", 0)) or (since and (day_of(rows[-1]) or since) < since):
            return rows


def day_of(row: dict) -> str | None:
    try:
        return datetime.strptime(row["arrival_date"], "%d/%m/%Y").date().isoformat()
    except (KeyError, TypeError, ValueError):
        return None


def plain(name: str) -> str:
    """The same goods are written "Onion Green", "Onion  green" and "Bengal Gram Dal (Chana Dal)", "Bengal Gram Dal(Chana Dal)"."""
    return "".join(name.lower().split())


def per_unit(rows: Iterable[dict], districts: Iterable[str], names: dict[str, tuple[int, str]]) -> dict[tuple[int, str], tuple[float, float, float]]:
    """(item, day) → lowest, usual and highest price for one kg or bundle. Several markets of a city are put together.

    names: the plain name there → (item, unit)
    """
    here, groups = {plain(district) for district in districts}, defaultdict(list)
    for row in rows:
        (item, unit), day = names.get(plain(str(row.get("commodity", ""))), (None, None)), day_of(row)
        if item is None or day is None or plain(str(row.get("district", ""))) not in here:
            continue  # the search there also finds similar words
        try:
            low, usual_, high = (float(row[name]) for name in ("min_price", "modal_price", "max_price"))
        except (KeyError, TypeError, ValueError):
            continue
        # below 100 it is the price of a bundle, or somebody typed the price of one kg by mistake
        if low <= usual_ <= high and (1 <= usual_ < QUINTAL if unit == "bundle" else usual_ >= QUINTAL):
            share = 1 if unit == "bundle" else QUINTAL
            groups[item, day].append((low / share, usual_ / share, high / share))
    return {place: (round(min(p[0] for p in found), 2), round(median(p[1] for p in found), 2), round(max(p[2] for p in found), 2))
            for place, found in groups.items()}


def update(db: sqlite3.Connection, key: str, city: sqlite3.Row, today: date, days: int | None = None, ask: Callable[[str, dict], dict] = ask) -> tuple[int, str | None]:
    """Stores the official prices since the last time, or of the last `days`. Returns how many there were and the newest day."""
    since = (today - timedelta(days=days or FIRST)).isoformat()
    last = db.execute("SELECT MAX(day) FROM price WHERE city = ? AND source = 'market'", (city["id"],)).fetchone()[0]
    if last and days is None:
        since = max(since, last)  # this day once more, because some markets are late
    districts, rows = city["district"].split("|"), []
    for district in districts:
        rows += fetch(key, NOW, {"filters[state.keyword]": city["state"], "filters[district]": district}, ask=ask)
        rows += fetch(key, ARCHIVE, {"filters[State]": city["state"], "filters[District]": district, "sort[Arrival_Date]": "desc"}, since, ask)
    names = {plain(name): (row["id"], row["unit"]) for row in db.execute("SELECT id, unit, market FROM item WHERE market IS NOT NULL") for name in row["market"].split("|")}
    found = {place: prices for place, prices in per_unit(rows, districts, names).items() if since <= place[1] <= today.isoformat()}
    with writing(db):
        db.executemany("INSERT OR REPLACE INTO price (item, city, day, low, usual, high, source) VALUES (?, ?, ?, ?, ?, ?, 'market')",
                       [(item, city["id"], day, *prices) for (item, day), prices in found.items()])
    return len(found), max((day for _, day in found), default=None)
