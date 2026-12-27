"""Accounts: a stall or a supplier, with a phone number and a password."""
from __future__ import annotations

import hashlib
import re
import sqlite3
import time
from functools import wraps

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import db
from .text import Problem, number

bp = Blueprint("accounts", __name__)

SHORTEST = 8  # characters of a password
TRIES, WAIT = 5, 600  # wrong passwords, and the seconds they are remembered
NOBODY = generate_password_hash("this account does not exist")


def ten_digits(phone: str) -> str:
    """"+91 98765 43210" → "9876543210"."""
    digits = re.sub(r"[\s()./-]", "", phone)
    digits = re.sub(r"^(\+91|0091|0(?=\d{10}$))", "", digits)
    if not re.fullmatch(r"[0-9]{10}", digits):
        raise Problem("A phone number has ten digits.")
    return digits


def long_enough(password: str) -> str:
    if len(password) < SHORTEST:
        raise Problem(f"The password needs at least {SHORTEST} characters.")
    return password


def details(form, role: str, cities: set[int]) -> dict:
    """The part of an account that its owner can change."""
    found = {"name": form.get("name", "").strip()[:60], "area": form.get("area", "").strip()[:60], "about": form.get("about", "").strip()[:400]}
    if len(found["name"]) < 2:
        raise Problem("Please give a name.")
    found["city"] = form.get("city", 0, type=int)
    if found["city"] not in cities:
        raise Problem("Please choose a city.")
    if role == "supplier":
        found["min_order"], found["fee"], hours = (number(form.get(name) or usual) for name, usual in (("min_order", "0"), ("fee", "0"), ("hours", "24")))
        if None in (found["min_order"], found["fee"], hours) or min(found["min_order"], found["fee"]) < 0 or not 1 <= hours <= 240:
            raise Problem("Smallest order and delivery fee cannot be below zero, and a delivery takes 1 to 240 hours.")
        found["hours"] = round(hours)
    return found


def add(connection: sqlite3.Connection, role: str, phone: str, password: str, day: str, **values) -> int:
    if role not in ("stall", "supplier"):
        raise Problem("Choose stall or supplier.")
    values = {"role": role, "phone": ten_digits(phone), "password": generate_password_hash(long_enough(password)), "since": day, **values}
    try:
        with db.writing(connection):
            return connection.execute(f"INSERT INTO account ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", (*values.values(),)).lastrowid
    except sqlite3.IntegrityError:
        raise Problem("There is already an account with this phone number.") from None


def check(connection: sqlite3.Connection, phone: str, password: str) -> int:
    """The account, if the password is right. After a few wrong ones it is closed for a while, also for the right one."""
    phone = ten_digits(phone)
    with db.writing(connection):  # every try counts as wrong until it is proved right, so many at once do not help
        connection.execute("DELETE FROM failed_login WHERE time < ?", (time.time() - WAIT,))
        if connection.execute("SELECT COUNT(*) FROM failed_login WHERE phone = ?", (phone,)).fetchone()[0] >= TRIES:
            raise Problem("Too many wrong passwords. Try again in ten minutes.")
        connection.execute("INSERT INTO failed_login (phone, time) VALUES (?, ?)", (phone, time.time()))
    row = connection.execute("SELECT id, password FROM account WHERE phone = ?", (phone,)).fetchone()
    # takes the same time for unknown numbers, so that a login does not tell who has an account
    if not check_password_hash(row["password"] if row else NOBODY, password) or row is None:
        raise Problem("Phone number or password is wrong.")
    connection.execute("DELETE FROM failed_login WHERE phone = ?", (phone,))
    return row["id"]


# ---------- pages ----------
def load(account: int) -> sqlite3.Row | None:
    return db.get().execute("SELECT a.*, c.name AS city_name FROM account a JOIN city c ON c.id = a.city WHERE a.id = ?", (account,)).fetchone()


def mark(me: sqlite3.Row) -> str:
    """Changes with the password, so that a new one logs out all other devices."""
    return hashlib.sha256(me["password"].encode()).hexdigest()[:16]


@bp.before_app_request
def who() -> None:
    me = load(session["account"]) if "account" in session else None
    g.me = me if me and session.get("mark") == mark(me) else None


def enter(account: int) -> None:
    session.clear()
    session.update(account=account, mark=mark(load(account)))
    session.permanent = True


def only(*roles: str):
    """For pages that need an account, or one of a certain kind."""
    def wrap(page):
        @wraps(page)
        def checked(*args, **values):
            if g.me is None:
                return redirect(url_for("accounts.login", then=request.full_path.rstrip("?") if request.method == "GET" else None))
            if roles and g.me["role"] not in roles:
                abort(404)
            return page(*args, **values)
        return checked
    return wrap


def cities() -> list[sqlite3.Row]:
    return db.get().execute("SELECT * FROM city ORDER BY name").fetchall()


@bp.route("/login", methods=["GET", "POST"])
def login():
    then = request.values.get("then", "")
    if request.method == "POST":
        try:
            enter(check(db.get(), request.form.get("phone", ""), request.form.get("password", "")))
        except Problem as problem:
            flash(str(problem), "bad")
            return render_template("login.html", then=then), 400
        return redirect(then if re.match(r"/(?![/\\])", then) else url_for("pages.home"))
    return render_template("login.html", then=then)


@bp.route("/join", methods=["GET", "POST"])
def join():
    role = "supplier" if request.values.get("role") == "supplier" else "stall"
    if request.method == "POST":
        try:
            values = details(request.form, role, {city["id"] for city in cities()})
            enter(add(db.get(), role, request.form.get("phone", ""), request.form.get("password", ""), db.today().isoformat(), **values))
        except Problem as problem:
            flash(str(problem), "bad")
            return render_template("join.html", role=role, cities=cities()), 400
        flash("Welcome! Start with what you have at your stall." if role == "stall" else "Welcome! Start with what you sell and for how much.", "good")
        return redirect(url_for("pages.stock_page" if role == "stall" else "pages.offers_page"))
    return render_template("join.html", role=role, cities=cities())


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("pages.home"))


@bp.route("/profile", methods=["GET", "POST"])
@only()
def profile():
    if request.method == "POST":
        try:
            if request.form.get("what") == "password":
                if not check_password_hash(g.me["password"], request.form.get("old", "")):
                    raise Problem("The old password is wrong.")
                values = {"password": generate_password_hash(long_enough(request.form.get("new", "")))}
            else:
                values = details(request.form, g.me["role"], {city["id"] for city in cities()})
        except Problem as problem:
            flash(str(problem), "bad")
            return render_template("profile.html", cities=cities()), 400
        db.get().execute(f"UPDATE account SET {', '.join(f'{name} = ?' for name in values)} WHERE id = ?", (*values.values(), g.me["id"]))
        enter(g.me["id"])
        flash("Saved.", "good")
        return redirect(url_for("accounts.profile"))
    return render_template("profile.html", cities=cities())
