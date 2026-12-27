"""StreetEats: stock, wholesale prices and orders for street food stalls and their suppliers."""
from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

import click
from flask import Flask, Response, abort, current_app, flash, redirect, render_template, request, url_for
from flask.cli import with_appcontext
from werkzeug.exceptions import HTTPException

from . import accounts, db, market, pages, sample, text
from .catalogue import CATEGORIES

__version__ = "2.0.0"

HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
PROBLEMS = {403: "This form came from another website, so nothing was changed.", 404: "There is no such page, or it belongs to somebody else.",
            413: "This is too much at once.", 500: "Something went wrong here. It was written down, please try again."}


def create_app(data: str | Path | None = None, made_up: bool = False, **settings) -> Flask:
    """data: the folder of the database. made_up: a sample market instead of the own data, new at every start."""
    folder = Path(data or os.environ.get("STREETEATS_DATA") or Path(__file__).parent.parent / "data")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("sample.db" if made_up else "streeteats.db")
    if made_up:
        path.unlink(missing_ok=True)

    app = Flask(__name__)
    app.config.update(
        DATABASE=str(path), SECRET_KEY=db.create(str(path)), MADE_UP=made_up, MARKET_KEY=os.environ.get("DATA_GOV_IN_KEY", ""),
        SESSION_COOKIE_NAME="streeteats", SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.environ.get("STREETEATS_HTTPS") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=60), MAX_CONTENT_LENGTH=200_000)
    app.config.update(settings)
    app.jinja_env.trim_blocks = app.jinja_env.lstrip_blocks = True
    app.jinja_env.filters.update(rupees=text.rupees, amount=text.amount, change=text.change, day=lambda value: text.day(value, db.today()))
    app.jinja_env.globals.update(CATEGORIES=CATEGORIES, STATES=pages.STATES, SHORTEST=accounts.SHORTEST, sample=sample)
    app.teardown_appcontext(db.close)
    if made_up:
        with app.app_context():
            sample.fill(db.get(), db.today())

    app.before_request(only_own_forms)  # comes before everything that reads the database
    app.register_blueprint(accounts.bp)
    app.register_blueprint(pages.bp)
    app.after_request(add_headers)
    app.register_error_handler(text.Problem, tell)
    app.register_error_handler(HTTPException, failed)
    app.cli.add_command(prices)
    return app


def only_own_forms() -> None:
    """Another website must not send a form in the name of somebody who is logged in here."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        site, origin = request.headers.get("Sec-Fetch-Site"), request.headers.get("Origin")
        if site not in ("same-origin", "none") if site else origin and urlsplit(origin).netloc != request.host:
            abort(403)


def add_headers(answer: Response) -> Response:
    answer.headers.update(HEADERS)
    if request.endpoint != "static":
        answer.headers["Cache-Control"] = "no-store"  # after logging out, the button "back" shows nothing private
    return answer


def tell(problem: text.Problem):
    """Something in a form does not fit: back to the page with the form, with a message."""
    flash(str(problem), "bad")
    came_from = urlsplit(request.referrer or "")
    again = request.method == "GET" and (came_from.path, came_from.query) == (request.path, request.query_string.decode())
    here = came_from.netloc == request.host and not again
    return redirect(came_from.path + (f"?{came_from.query}" if came_from.query else "") if here else url_for("pages.home"))


def failed(error: HTTPException):
    return render_template("error.html", code=error.code, message=PROBLEMS.get(error.code, error.description)), error.code


@click.command("prices")
@click.argument("cities", nargs=-1)
@click.option("--days", type=click.IntRange(1, 400), help="So many days back. Without: everything since the last time, at first two weeks.")
@with_appcontext
def prices(cities: tuple[str, ...], days: int | None) -> None:
    """Gets official wholesale prices, for the CITIES or for all with an account."""
    connection, wanted = db.get(), {name.lower() for name in cities}
    if not current_app.config["MARKET_KEY"]:
        raise click.ClickException("DATA_GOV_IN_KEY is missing. A key is free: https://www.data.gov.in/")
    known = connection.execute("SELECT *, EXISTS (SELECT 1 FROM account WHERE city = city.id) AS used FROM city ORDER BY name").fetchall()
    if wrong := wanted - {city["name"].lower() for city in known}:
        raise click.ClickException(f"Unknown: {', '.join(sorted(wrong))}. Possible are {', '.join(city['name'] for city in known)}.")
    chosen = [city for city in known if (city["name"].lower() in wanted if wanted else city["used"])]
    worked = 0
    for city in chosen:
        try:
            count, newest = market.update(connection, current_app.config["MARKET_KEY"], city, db.today(), days)
            click.echo(f"{city['name']}: {count} prices" + (f", the newest from {newest}" if newest else ""))
            worked += 1
        except text.Problem as problem:
            click.echo(f"{city['name']}: {problem}", err=True)
    if chosen and not worked:
        raise SystemExit(1)
