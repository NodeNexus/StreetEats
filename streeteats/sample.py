"""A made-up market to try everything with. The same numbers every time, counted back from today."""
from __future__ import annotations

import math
import sqlite3
from datetime import date, timedelta
from random import Random

from werkzeug.security import generate_password_hash

from .db import writing

PASSWORD = "streeteats"
DAYS = 90

# wholesale price in rupees for one kg or bundle, and by how much it changes in a day
PRICES = {
    "Brinjal": (28, .03), "Cabbage": (16, .03), "Capsicum": (45, .03), "Carrot": (30, .025), "Cauliflower": (24, .035), "Green Chilli": (42, .035),
    "Green Peas": (48, .03), "Lemon": (55, .03), "Onion": (24, .025), "Potato": (18, .015), "Tomato": (26, .04), "Cumin Seeds": (230, .006),
    "Fenugreek Seeds": (70, .005), "Garlic": (140, .02), "Ginger": (70, .02), "Mustard Seeds": (62, .005), "Arhar Dal": (115, .005), "Chana Dal": (78, .005),
    "Moong Dal": (98, .005), "Rice": (42, .003), "Sugar": (41, .003), "Wheat Flour": (31, .003), "Coriander": (8, .04), "Mint": (7, .03), "Spinach": (10, .03),
}
CITY = {"Ahmedabad": .97, "Bengaluru": 1.04, "Chennai": 1.06, "Delhi": .98, "Hyderabad": 1.0, "Indore": .9, "Kolkata": 1.02, "Lucknow": .93, "Mumbai": 1.1, "Pune": 1.0}
# what happened in the last week, so that there is something to see
LATELY = {("Onion", "Mumbai"): 1.24, ("Tomato", "Mumbai"): .8, ("Green Chilli", "Mumbai"): 1.19, ("Lemon", "Delhi"): 1.22, ("Garlic", "Bengaluru"): .83}

# name, city, area, about, smallest order, delivery fee, hours, what they sell for which price
SUPPLIERS = [
    ("Fresh Farm Vegetables", "Mumbai", "Vashi", "Vegetables and herbs straight from farms around Nashik. We sort every crate before it leaves.", 500, 30, 4,
     {"Onion": 38, "Potato": 24, "Tomato": 27, "Green Chilli": 62, "Lemon": 70, "Capsicum": 56, "Carrot": 38, "Cabbage": 21, "Cauliflower": 31, "Brinjal": 36, "Green Peas": 60, "Coriander": 11, "Mint": 9, "Spinach": 13, "Curry Leaves": 8}),
    ("Crawford Greens", "Mumbai", "Crawford Market", "Large amounts at low prices. Order in the evening, it comes in the morning.", 900, 50, 10,
     {"Onion": 35, "Potato": 21.5, "Tomato": 25, "Green Chilli": 58, "Cabbage": 19, "Cauliflower": 28, "Garlic": 165, "Ginger": 86, "Coriander": 9, "Mint": 8}),
    ("Golden Grains Co.", "Mumbai", "Masjid Bunder", "Rice, flour and dals since 2015.", 1000, 60, 24,
     {"Rice": 52, "Wheat Flour": 36, "Maida": 38, "Besan": 92, "Chana Dal": 88, "Arhar Dal": 128, "Moong Dal": 110, "Poha": 46, "Suji": 40, "Sugar": 45, "Salt": 18, "Cooking Oil": 138}),
    ("Spice Master Trading", "Mumbai", "Lalbaug", "Whole spices and our own masala, ground every week.", 400, 40, 12,
     {"Cumin Seeds": 290, "Red Chilli Powder": 320, "Turmeric Powder": 210, "Coriander Powder": 170, "Garam Masala": 480, "Mustard Seeds": 85, "Fenugreek Seeds": 95, "Asafoetida": 1450}),
    ("Dadar Dairy and Bakery", "Mumbai", "Dadar", "Milk and curd twice a day, pav from our own oven.", 300, 20, 3,
     {"Milk": 62, "Curd": 78, "Paneer": 340, "Butter": 520, "Cheese": 430, "Pav": 22, "Bread": 38}),
    ("Sab Kuch Store", "Mumbai", "Bandra West", "Nearly everything for a stall in one delivery, also small amounts.", 300, 25, 2,
     {"Onion": 42, "Potato": 27, "Tomato": 31, "Green Chilli": 70, "Coriander": 13, "Mint": 11, "Lemon": 78, "Curd": 84, "Pav": 25, "Bread": 42, "Besan": 104, "Cooking Oil": 149, "Sugar": 49, "Salt": 20, "Tea Leaves": 380, "Ketchup": 120, "Red Chilli Powder": 350}),
    ("Azadpur Fresh", "Delhi", "Azadpur", "Vegetables from the largest market of the city.", 600, 40, 6,
     {"Onion": 27, "Potato": 19, "Tomato": 33, "Green Chilli": 52, "Lemon": 80, "Ginger": 78, "Garlic": 155, "Coriander": 8}),
    ("KR Market Spices", "Bengaluru", "KR Market", "Spices and dals for restaurants and stalls.", 500, 40, 18,
     {"Cumin Seeds": 275, "Turmeric Powder": 195, "Red Chilli Powder": 300, "Mustard Seeds": 80, "Arhar Dal": 125, "Garlic": 135}),
]
STALLS = [
    ("Raj's Mumbai Chaat", "Mumbai", "Bandra West", "Pani puri, bhel and vada pav since 2020."),
    ("Mumbai Chaat Corner", "Mumbai", "Juhu", "Chaat by the beach."),
    ("Dadar Vada Pav Centre", "Mumbai", "Dadar", "Only vada pav, but good."),
    ("Delhi Street Kitchen", "Delhi", "Connaught Place", "A food truck with chole and rolls."),
]
# item: has now, warn at, full, used in a day
STOCK = {
    "Potato": (22, 10, 40, 5.5), "Onion": (3.5, 5, 25, 3), "Tomato": (4, 5, 20, 2.4), "Green Chilli": (.4, .5, 2, .25), "Lemon": (1.4, .5, 3, .3), "Coriander": (3, 5, 20, 3),
    "Mint": (6, 4, 12, 1.5), "Pav": (8, 10, 40, 7), "Besan": (6, 3, 10, .9), "Chana Dal": (4, 2, 8, .5), "Cooking Oil": (7.5, 5, 15, 1.1), "Curd": (1.5, 2, 6, .8),
    "Red Chilli Powder": (.8, .3, 1, .06), "Cumin Seeds": (.35, .2, .5, .03), "Sugar": (5, 2, 10, .5), "Salt": (3, 1, 5, .2),
}
# stall, supplier, days ago, days until it was paid, goods, stars and text of the stall, stars and text of the supplier
HISTORY = [
    (0, 0, 24, 1, {"Onion": 15, "Potato": 20, "Tomato": 10}, (5, "Excellent vegetables, always fresh and on time."), (5, "Pays the next day, clear orders.")),
    (0, 2, 21, 2, {"Besan": 8, "Chana Dal": 6, "Cooking Oil": 5}, (4, "Good quality and fair prices. The delivery came a little late."), (5, "")),
    (0, 3, 19, 1, {"Red Chilli Powder": 1, "Cumin Seeds": .5}, (5, "The masala makes our chaat."), (4, "Friendly, small orders.")),
    (0, 1, 13, 2, {"Onion": 20, "Potato": 15, "Coriander": 10}, (4, "Cheap. A few onions were soft."), (5, "")),
    (0, 4, 8, 0, {"Pav": 30, "Curd": 4}, (5, "Pav still warm at seven in the morning!"), (5, "Always there when we deliver.")),
    (0, 0, 5, 1, {"Potato": 30, "Tomato": 8, "Green Chilli": 1}, (5, ""), None),
    (1, 0, 16, 3, {"Onion": 12, "Tomato": 12}, (5, "Never had to send anything back."), (4, "")),
    (1, 2, 12, 6, {"Rice": 15, "Wheat Flour": 10}, (4, "Good rice and flour. Sometimes the delivery is delayed."), (3, "We had to ask for the money twice.")),
    (1, 5, 6, 2, {"Onion": 5, "Pav": 10}, (3, "Quick, but you pay for it."), (4, "")),
    (2, 4, 10, 0, {"Pav": 60}, (5, "The best pav in Dadar."), (5, "Our best customer.")),
    (2, 1, 9, 1, {"Potato": 45}, (4, "Good price for a large order."), (5, "")),
    (2, 3, 4, 1, {"Red Chilli Powder": 1.5}, (5, "Hot, as it should be."), None),
    (3, 6, 14, 9, {"Onion": 15, "Potato": 15}, (4, "Fresh every time."), (2, "Paid after nine days.")),
]


def fill(db: sqlite3.Connection, today: date) -> None:
    """Fills an empty database."""
    chance = Random(20)
    items = {row["name"]: row["id"] for row in db.execute("SELECT id, name FROM item")}
    cities = {row["name"]: row["id"] for row in db.execute("SELECT id, name FROM city")}
    password = generate_password_hash(PASSWORD)

    def ago(days: int) -> str:
        return (today - timedelta(days=days)).isoformat()

    with writing(db):
        db.executemany("INSERT INTO price VALUES (?, ?, ?, ?, ?, ?, 'market')", _prices(chance, items, cities, today))

        def account(role: str, number: int, name: str, city: str, area: str, about: str, since: int, **more) -> int:
            values = {"role": role, "phone": f"{number:010d}", "password": password, "name": name, "city": cities[city], "area": area, "about": about, "since": ago(since), **more}
            return db.execute(f"INSERT INTO account ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", (*values.values(),)).lastrowid

        stalls = [account("stall", 1 + n, *stall, 400 - 60 * n) for n, stall in enumerate(STALLS)]
        suppliers = []
        for n, (name, city, area, about, min_order, fee, hours, goods) in enumerate(SUPPLIERS):
            suppliers.append(account("supplier", 11 + n, name, city, area, about, 700 - 50 * n, min_order=min_order, fee=fee, hours=hours))
            db.executemany("INSERT INTO offer VALUES (?, ?, ?)", [(suppliers[-1], items[item], price) for item, price in goods.items()])

        def order(stall: int, supplier: int, days: int, goods: dict, state: str, paid: int | None = None) -> int:
            number = db.execute("INSERT INTO orders (stall, supplier, state, fee, day, delivered, paid) VALUES (?, ?, ?, ?, ?, ?, ?)",
                                (stalls[stall], suppliers[supplier], state, SUPPLIERS[supplier][5], ago(days + (state == "delivered")),
                                 ago(days) if state == "delivered" else None, None if paid is None else ago(days - paid))).lastrowid
            db.executemany("INSERT INTO line VALUES (?, ?, ?, ?)", [(number, items[item], amount, SUPPLIERS[supplier][7][item]) for item, amount in goods.items()])
            return number

        for stall, supplier, days, paid, goods, *opinions in HISTORY:
            number = order(stall, supplier, days, goods, "delivered", paid)
            for author, opinion in zip(("stall", "supplier"), opinions, strict=True):
                if opinion:
                    db.execute("INSERT INTO review VALUES (?, ?, ?, ?, ?)", (number, author, *opinion, ago(days - 1)))
        order(0, 4, 0, {"Pav": 20, "Milk": 5}, "confirmed")
        order(1, 0, 0, {"Onion": 10, "Tomato": 8, "Coriander": 10}, "pending")
        order(2, 0, 1, {"Potato": 30}, "confirmed")

        for item, (now, low, full, a_day) in STOCK.items():
            db.execute("INSERT INTO stock VALUES (?, ?, ?, ?, ?)", (stalls[0], items[item], now, low, full))
            moves = [(ago(days), -round(a_day * chance.uniform(.75, 1.25), 2), "used", None) for days in range(14, 0, -1)]
            moves += [(ago(days), goods[item], "delivered", SUPPLIERS[supplier][7][item]) for stall, supplier, days, _, goods, *_ in HISTORY if stall == 0 and days < 15 and item in goods]
            start = now - sum(move[1] for move in moves)
            if start < full * .3:  # so that it never was below zero in between
                moves.append((ago(7), round(full, 2), "bought", None))
                start = now - sum(move[1] for move in moves)
            db.executemany("INSERT INTO movement (stall, item, day, change, reason, price) VALUES (?, ?, ?, ?, ?, ?)",
                           [(stalls[0], items[item], day, change, reason, price) for day, change, reason, price in sorted([(ago(15), round(start, 2), "counted", None), *moves])])


def _prices(chance: Random, items: dict[str, int], cities: dict[str, int], today: date) -> list[tuple]:
    rows = []
    for name, (base, moves) in PRICES.items():
        for city, factor in CITY.items():
            level = chance.gauss(0, 3 * moves)
            for days in range(DAYS, -1, -1):
                level = .96 * level + chance.gauss(0, moves)
                lately = LATELY.get((name, city), 1) ** max(0, (7 - days) / 7)
                usual = base * factor * math.exp(level) * lately
                rows.append((items[name], cities[city], (today - timedelta(days=days)).isoformat(),
                             round(usual * chance.uniform(.78, .9)), round(usual, 1), round(usual * chance.uniform(1.1, 1.25))))
    return rows
