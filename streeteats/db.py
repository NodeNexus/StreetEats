"""The database: one SQLite file, one connection for each request."""
from __future__ import annotations

import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from flask import current_app, g

from .catalogue import CITIES, ITEMS

INDIA = timezone(timedelta(hours=5, minutes=30))


def connect(path: str) -> sqlite3.Connection:
    connection = sqlite3.connect(path, timeout=10, isolation_level=None)  # every statement counts at once, except inside of writing()
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def create(path: str) -> str:
    """Makes what is missing: tables, items, cities and the secret for the logins, which is returned."""
    Path(path).touch(mode=0o600)
    connection = connect(path)
    try:
        connection.executescript((Path(__file__).parent / "schema.sql").read_text("utf-8"))
        with writing(connection):
            connection.executemany("INSERT INTO city (name, state, district) VALUES (?, ?, ?) "
                                   "ON CONFLICT (name) DO UPDATE SET state = excluded.state, district = excluded.district", CITIES)
            connection.executemany("INSERT INTO item (name, hindi, category, unit, market) VALUES (?, ?, ?, ?, ?) "
                                   "ON CONFLICT (name) DO UPDATE SET market = excluded.market", ITEMS)
            connection.execute("INSERT OR IGNORE INTO setting VALUES ('secret', ?)", (secrets.token_hex(32),))
        return connection.execute("SELECT value FROM setting WHERE name = 'secret'").fetchone()[0]
    finally:
        connection.close()


@contextmanager
def writing(connection: sqlite3.Connection) -> Iterator[None]:
    """All or nothing. Others wait meanwhile, so that no change gets lost between looking something up and changing it."""
    connection.execute("BEGIN IMMEDIATE")
    with connection:
        yield


def get() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close(_error=None) -> None:
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def today() -> date:
    """The day in India, wherever the server is."""
    return current_app.config.get("TODAY") or datetime.now(INDIA).date()
