"""The sample, the first start, and the commands."""
import os
import sqlite3
import stat
import sys
from datetime import datetime, timezone

import pytest

from streeteats import create_app, db, sample
from streeteats import market as prices
from streeteats.text import Problem

from .conftest import RAJ, TODAY, Visitor


def test_the_sample_is_possible(base):
    """The made-up numbers have to fit together like real ones."""
    for stall, item, amount in [tuple(row) for row in base.execute("SELECT stall, item, amount FROM stock")]:
        level = 0
        for row in base.execute("SELECT change FROM movement WHERE stall = ? AND item = ? ORDER BY day, id", (stall, item)):
            level = round(level + row["change"], 3)
            assert level >= -0.001, (stall, item)
        assert level == pytest.approx(amount), (stall, item)
    small = base.execute("SELECT o.id FROM orders o JOIN account a ON a.id = o.supplier WHERE (SELECT SUM(amount * price) FROM line WHERE orders = o.id) < a.min_order").fetchall()
    assert [row["id"] for row in small] == []
    assert base.execute("SELECT COUNT(*) FROM review r JOIN orders o ON o.id = r.orders WHERE o.state != 'delivered' OR r.day < o.delivered OR r.day > ?", (TODAY.isoformat(),)).fetchone()[0] == 0
    assert base.execute("SELECT COUNT(*) FROM orders WHERE delivered < day OR paid < delivered OR paid > ?", (TODAY.isoformat(),)).fetchone()[0] == 0
    assert base.execute("SELECT COUNT(*) FROM price WHERE NOT (low <= usual AND usual <= high)").fetchone()[0] == 0
    names = {row["name"] for row in base.execute("SELECT name FROM item")}
    assert names >= set(sample.PRICES) | set(sample.STOCK) | {item for one in sample.SUPPLIERS for item in one[-1]}


def test_the_same_sample_every_time(tmp_path):
    def content(folder):
        app = create_app(tmp_path / folder, made_up=True, TODAY=TODAY)
        connection = db.connect(app.config["DATABASE"])
        found = [[tuple(row) for row in connection.execute(f"SELECT * FROM {table}")] for table in ("price", "movement", "orders", "line", "review", "stock", "offer")]
        connection.close()
        return found
    assert content("one") == content("two")


def test_own_data_and_sample_stay_apart(tmp_path):
    own = create_app(tmp_path, TODAY=TODAY, TESTING=True)
    visitor = Visitor(own)
    visitor.get("/join?role=stall")
    visitor.press("Join", name="My own stall", city="1", phone="9876543210", password="long enough")
    made_up = create_app(tmp_path, made_up=True, TODAY=TODAY, TESTING=True)
    assert Visitor(made_up, RAJ) and own.config["DATABASE"] != made_up.config["DATABASE"]
    again = create_app(tmp_path, TODAY=TODAY, TESTING=True)
    assert again.config["SECRET_KEY"] == own.config["SECRET_KEY"] != made_up.config["SECRET_KEY"], "people stay logged in after a restart"
    visitor.browser = again.test_client()
    visitor.get("/login")
    visitor.press("Log in", phone="9876543210", password="long enough")
    visitor.sees("My own stall")
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(again.config["DATABASE"]).st_mode) == 0o600


def test_a_new_catalogue_reaches_an_old_database(tmp_path, monkeypatch):
    create_app(tmp_path)
    monkeypatch.setattr(db, "ITEMS", [("Onion", "प्याज़", "Vegetables", "kg", "Onion|Onion Red"), ("Kokum", "कोकम", "Spices", "kg", None)])
    app = create_app(tmp_path)
    connection = db.connect(app.config["DATABASE"])
    assert connection.execute("SELECT id, market FROM item WHERE name = 'Onion'").fetchone()[:] == (9, "Onion|Onion Red")
    assert connection.execute("SELECT COUNT(*) FROM item").fetchone()[0] == 55
    connection.close()


def test_the_sample_leaves_nothing_open(tmp_path, monkeypatch):
    opened, connect = [], db.connect
    monkeypatch.setattr(db, "connect", lambda *args: opened.append(connect(*args)) or opened[-1])
    create_app(tmp_path, made_up=True)
    assert opened
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            connection.execute("SELECT 1")


def test_the_day_in_india(tmp_path, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, zone):
            return datetime(2026, 12, 27, 18, 45, tzinfo=timezone.utc).astimezone(zone)
    monkeypatch.setattr(db, "datetime", Clock)
    with create_app(tmp_path).app_context():
        assert db.today().isoformat() == "2026-12-28", "a quarter past midnight in India"


def test_the_command_for_prices(market, monkeypatch):
    def update(_, key, city, today, days):
        if city["name"] == "Delhi":
            raise Problem("data.gov.in is busy.")
        return (7 * (days or 1), "2026-12-26") if city["name"] != "Pune" else (0, None)
    monkeypatch.setattr(prices, "update", update)
    run = market.test_cli_runner().invoke
    missing = run(args=["prices"])
    assert missing.exit_code == 1 and "DATA_GOV_IN_KEY is missing" in missing.output
    market.config["MARKET_KEY"] = "my-key"
    everybody = run(args=["prices"])
    assert everybody.exit_code == 0 and everybody.output.split("\n")[:3] == ["Bengaluru: 7 prices, the newest from 2026-12-26", "Delhi: data.gov.in is busy.", "Mumbai: 7 prices, the newest from 2026-12-26"]
    assert run(args=["prices", "pune", "Mumbai", "--days", "10"]).output == "Mumbai: 70 prices, the newest from 2026-12-26\nPune: 0 prices\n"
    assert run(args=["prices", "Delhi"]).exit_code == 1
    assert "Unknown: paris. Possible are Ahmedabad" in run(args=["prices", "Paris"]).output
