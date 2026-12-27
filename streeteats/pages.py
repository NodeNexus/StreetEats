"""All pages except for the ones about accounts."""
from __future__ import annotations

import re
import sqlite3
import time
from datetime import timedelta

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from . import chart, db, market, stock, trade
from .accounts import cities, only
from .catalogue import CATEGORIES
from .text import Problem, day, number

bp = Blueprint("pages", __name__)

STATES = {"pending": "waiting for an answer", "confirmed": "confirmed", "delivered": "arrived", "cancelled": "cancelled", "declined": "declined"}
OPEN, CLOSED = ("pending", "confirmed"), ("delivered", "cancelled", "declined")
PAUSE = 600  # seconds between two questions to data.gov.in about the same city


# ---------- reading forms ----------
def read(name: str, label: str, empty: float | None = None) -> float | None:
    """A number from the form. Without a default it has to be there."""
    written = request.form.get(name, "").strip()
    if not written and empty is None:
        raise Problem(f"Please fill in “{label}”.")
    return to_number(written) if written else empty


def to_number(written: str) -> float:
    found = number(written)
    if found is None:
        raise Problem(f"“{written[:20]}” is not a number.")
    return found


def amounts(form, name: str = "amount", zeros: bool = False) -> dict[int, float]:
    """The fields "amount-3", "amount-14", … as {item: number}, without empty ones."""
    found = {}
    for field, written in form.items():
        if (match := re.fullmatch(rf"{name}-(\d{{1,9}})", field)) and written.strip():
            value = to_number(written.strip())
            if value < 0:
                raise Problem("An amount cannot be below zero.")
            if value or zeros:
                found[int(match[1])] = value
    return found


def items() -> list[sqlite3.Row]:
    return db.get().execute("SELECT * FROM item ORDER BY id").fetchall()


def item_or_404(number: int) -> sqlite3.Row:
    return db.get().execute("SELECT * FROM item WHERE id = ?", (number,)).fetchone() or abort(404)


def chosen_city() -> sqlite3.Row:
    """From the address, else the own one, else the one where most people are."""
    known = {city["id"]: city for city in cities()}
    best = db.get().execute("SELECT city FROM account GROUP BY city ORDER BY COUNT(*) DESC, city LIMIT 1").fetchone()
    for wanted in (request.args.get("city", type=int), g.me and g.me["city"], best and best["city"]):
        if wanted in known:
            return known[wanted]
    return next(iter(known.values()))


# ---------- start ----------
@bp.get("/")
def home():
    connection, today = db.get(), db.today()
    if g.me is None:
        city = chosen_city()
        return render_template("welcome.html", city=city, prices=market.overview(connection, city["id"], today)[:8])
    prices = market.overview(connection, g.me["city"], today)
    figures = {"month": trade.turnover(connection, g.me, today), "owed": trade.owed(connection, g.me)}
    unpaid = [order for order in trade.orders(connection, g.me, ["delivered"]) if order["paid"] is None]
    if g.me["role"] == "stall":
        rows = stock.listing(connection, g.me, today)
        return render_template("stall.html", rows=rows, low=[row for row in rows if row["state"] != "fine"], open=trade.orders(connection, g.me, OPEN), unpaid=unpaid,
                               moved=market.moved(prices, (row["id"] for row in rows)), figures={**figures, "value": sum(row["value"] or 0 for row in rows)})
    goods = trade.offers(connection, g.me["id"], g.me["city"], today)
    return render_template("supplier_home.html", new=trade.orders(connection, g.me, ["pending"]), next=trade.orders(connection, g.me, ["confirmed"]), unpaid=unpaid, goods=goods,
                           moved=market.moved(prices, (row["id"] for row in goods)), figures={**figures, "rating": trade.ratings(connection, "supplier").get(g.me["id"])})


# ---------- stock ----------
@bp.get("/stock")
@only("stall")
def stock_page():
    rows = stock.listing(db.get(), g.me, db.today())
    kept = {row["id"] for row in rows}
    return render_template("stock.html", rows=rows, others=[item for item in items() if item["id"] not in kept], history=stock.history(db.get(), g.me["id"]),
                           lost=sum(row["lost"] or 0 for row in rows))


@bp.post("/stock")
@only("stall")
def stock_add():
    item = item_or_404(request.form.get("item", 0, type=int))
    have, low, full = read("amount", "there now", 0.0), read("low", "warn at"), read("full", "fill up to")
    stock.keep(db.get(), g.me["id"], item["id"], low, full)
    stock.count(db.get(), g.me["id"], {item["id"]: have}, db.today())
    flash(f"{item['name']} is in your list now.", "good")
    return redirect(url_for("pages.stock_page", _anchor=f"item-{item['id']}"))


@bp.post("/stock/<int:item>")
@only("stall")
def stock_change(item: int):
    connection, me, what, name = db.get(), g.me["id"], request.form.get("what", ""), item_or_404(item)["name"]
    if what == "drop":
        stock.drop(connection, me, item)
        flash(f"{name} is not in your list any more.", "good")
        return redirect(url_for("pages.stock_page"))
    if what == "keep":
        stock.keep(connection, me, item, read("low", "warn at"), read("full", "fill up to"))
    elif what == "counted":
        stock.count(connection, me, {item: read("amount", "there now")}, db.today())
    else:
        price = read("price", "price", 0.0) if what == "bought" else None
        stock.change(connection, me, item, read("amount", "amount"), what, db.today(), price or None)
    flash(f"{name}: saved.", "good")
    return redirect(url_for("pages.stock_page", _anchor=f"item-{item}"))


@bp.route("/stock/evening", methods=["GET", "POST"])
@only("stall")
def evening():
    if request.method == "POST":
        changed = stock.count(db.get(), g.me["id"], amounts(request.form, "left", zeros=True), db.today(), "used")
        flash(f"{changed} {'item' if changed == 1 else 'items'} changed. Good night!" if changed else "Nothing has changed.", "good")
        return redirect(url_for("pages.home"))
    return render_template("evening.html", rows=[row for row in stock.listing(db.get(), g.me, db.today()) if row["amount"] > 0])


# ---------- shopping ----------
@bp.get("/shopping")
@only("stall")
def shopping():
    rows = {row["id"]: row for row in stock.listing(db.get(), g.me, db.today())}
    known = {item["id"]: item for item in items()}
    typed = any(name.startswith("amount-") for name in request.args)
    needs = {item: amount for item, amount in amounts(request.args).items() if item in known} if typed else stock.needs(list(rows.values()))
    added = request.args.get("add", 0, type=int)
    if added in known and added not in needs:
        row = rows.get(added)
        needs[added] = stock.whole(max(0, row["full"] - row["amount"] - row["coming"]) if row else 1, known[added]["unit"])
    return render_template("shopping.html", needs=dict(sorted(needs.items())), rows=rows, known=known, typed=typed, plan=trade.plan_for(db.get(), g.me, needs))


@bp.post("/shopping")
@only("stall")
def shopping_order():
    number = trade.order(db.get(), g.me["id"], request.form.get("supplier", 0, type=int), amounts(request.form), db.today(), request.form.get("note", ""), amounts(request.form, "price"))
    flash(f"Order {number} is sent. You see here when it is confirmed.", "good")
    rest = amounts(request.form, "rest")
    return redirect(url_for("pages.shopping", **{f"amount-{item}": f"{amount:g}" for item, amount in rest.items()}) if rest else url_for("pages.order_page", number=number))


# ---------- prices ----------
@bp.get("/prices")
def prices():
    if item := request.args.get("item", type=int):
        return redirect(url_for("pages.price", item=item))
    city = chosen_city()
    rows = market.overview(db.get(), city["id"], db.today())
    groups = [(category, [row for row in rows if row["category"] == category]) for category in CATEGORIES]
    return render_template("prices.html", city=city, cities=cities(), groups=[group for group in groups if group[1]],
                           newest=max((row["day"] for row in rows), default=None), missing=[item for item in items() if item["id"] not in {row["id"] for row in rows}])


@bp.route("/prices/<int:item>", methods=["GET", "POST"])
def price(item: int):
    found, city, connection, today = item_or_404(item), chosen_city(), db.get(), db.today()
    if request.method == "POST":
        return report(found)
    days = 90 if request.args.get("days") == "90" else 30
    series, start = market.series(connection, item, city["id"], today, days), today - timedelta(days=days)
    paid = stock.paid(connection, g.me["id"], item, start) if g.me and g.me["role"] == "stall" and g.me["city"] == city["id"] else []
    everywhere = market.cities(connection, item, today)
    return render_template("price.html", item=found, city=city, cities=cities(), days=days, series=series, everywhere=everywhere, sellers=trade.sellers(connection, item, city["id"]),
                           most=max((row["usual"] for row in everywhere), default=0), pictures=[chart.picture(series, paid, start, today, width) for width in (860, 360)], paid=paid,
                           today_known=any(row["day"] == today.isoformat() and row["source"] == "market" for row in series))


@only()
def report(item: sqlite3.Row):
    market.report(db.get(), g.me, item["id"], read("price", "price"), db.today())
    flash(f"Thank you! Others in {g.me['city_name']} see it too.", "good")
    return redirect(url_for("pages.price", item=item["id"]))


@bp.post("/prices/update")
@only()
def update():
    connection, key = db.get(), current_app.config["MARKET_KEY"]
    city = connection.execute("SELECT * FROM city WHERE id = ?", (g.me["city"],)).fetchone()
    if not key:
        abort(404)
    with db.writing(connection):
        last = connection.execute("SELECT value FROM setting WHERE name = ?", (f"asked {city['id']}",)).fetchone()
        if last and time.time() - float(last["value"]) < PAUSE:
            raise Problem("The prices were fetched a few minutes ago.")
        connection.execute("INSERT OR REPLACE INTO setting VALUES (?, ?)", (f"asked {city['id']}", str(time.time())))
    count, newest = market.update(connection, key, city, db.today())
    flash(f"{count} official prices for {city['name']}, the newest from {day(newest, db.today())}." if count else f"There are no new official prices for {city['name']}.", "good" if count else "bad")
    return redirect(url_for("pages.prices"))


# ---------- suppliers ----------
@bp.get("/suppliers")
def suppliers():
    category = request.args.get("category")
    city = None if request.args.get("city") == "all" else chosen_city()
    return render_template("suppliers.html", suppliers=trade.suppliers(db.get(), city and city["id"], category if category in CATEGORIES else None), city=city, cities=cities(), category=category)


@bp.route("/suppliers/<int:number>", methods=["GET", "POST"])
def supplier(number: int):
    connection = db.get()
    found = next((one for one in trade.suppliers(connection) if one["id"] == number), None) or abort(404)
    typed, code = {}, 200
    if request.method == "POST":
        if g.me is None or g.me["role"] != "stall":
            abort(404)
        try:
            typed = {name: value for name, value in request.form.items() if name.startswith("amount-")}
            new = trade.order(connection, g.me["id"], number, amounts(request.form), db.today(), request.form.get("note", ""), amounts(request.form, "price"))
            flash(f"Order {new} is sent. You see here when it is confirmed.", "good")
            return redirect(url_for("pages.order_page", number=new))
        except Problem as problem:  # what was typed stays
            flash(str(problem), "bad")
            code = 400
    reviews = trade.reviews(connection, number, "supplier")
    return render_template("supplier.html", supplier=found, offers=trade.offers(connection, number, found["city"], db.today()), reviews=reviews, typed=typed,
                           stars_of={n: sum(review["stars"] == n for review in reviews) for n in range(5, 0, -1)}), code


@bp.route("/offers", methods=["GET", "POST"])
@only("supplier")
def offers_page():
    connection, known, typed, code = db.get(), items(), {}, 200
    if request.method == "POST":
        typed = {name: value for name, value in request.form.items() if name.startswith("price-")}
        try:
            prices = {item["id"]: to_number(typed[field].strip()) if typed[field].strip() else None for item in known if (field := f"price-{item['id']}") in typed}
            trade.set_offers(connection, g.me["id"], prices)
            flash("Your prices are saved.", "good")
            return redirect(url_for("pages.offers_page"))
        except Problem as problem:
            flash(str(problem), "bad")
            code = 400
    mine = {row["id"]: row["price"] for row in trade.offers(connection, g.me["id"], g.me["city"], db.today())}
    return render_template("offers.html", items=known, mine=mine, typed=typed, usual=market.usual(connection, g.me["city"], db.today()), percent=market.percent), code


# ---------- orders ----------
@bp.get("/orders")
@only()
def orders():
    return render_template("orders.html", open=trade.orders(db.get(), g.me, OPEN), closed=trade.orders(db.get(), g.me, CLOSED))


@bp.get("/orders/<int:number>")
@only()
def order_page(number: int):
    order = trade.one_order(db.get(), g.me, number) or abort(404)
    other = order["supplier" if g.me["role"] == "stall" else "stall"]
    return render_template("order.html", order=order, other=other, customer=trade.customer(db.get(), other["id"]) if g.me["role"] == "supplier" else None,
                           mine=order["reviews"].get(g.me["role"]), theirs=order["reviews"].get(trade.other(g.me["role"])))


@bp.post("/orders/<int:number>/<action>")
@only()
def order_step(number: int, action: str):
    if action == "review":
        trade.review(db.get(), g.me, number, request.form.get("stars", 0, type=int), request.form.get("text", ""), db.today())
        flash("Thank you for your review.", "good")
    elif action in ("confirm", "decline", "cancel", "arrived", "paid"):
        trade.step(db.get(), g.me, number, action, db.today())
        said = {"confirm": "Confirmed.", "decline": "Declined.", "cancel": "Cancelled.", "arrived": "The goods are in your stock now.", "paid": "Marked as paid."}[action]
        flash(f"Order {number}: {said}", "good")
    else:
        abort(404)
    return redirect(url_for("pages.order_page", number=number))
