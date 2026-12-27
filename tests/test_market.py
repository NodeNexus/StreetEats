import io
import json
import urllib.error
from datetime import timedelta
from pathlib import Path

import pytest

from streeteats import market
from streeteats.text import Problem

from .conftest import CORNER, FRESH, KR, RAJ, TODAY

ROWS = json.loads((Path(__file__).parent / "pune.json").read_text("utf-8"))  # data.gov.in, 27 December 2026, Government Open Data License – India


@pytest.fixture
def pune(base):
    return base.execute("SELECT * FROM city WHERE name = 'Pune'").fetchone()


def answers(today=(), archive=(), size=10, breaks_after=None):
    """data.gov.in for tests: gives a few rows at a time."""
    asked = []

    def ask(resource, query):
        asked.append((resource, query))
        if breaks_after is not None and len(asked) > breaks_after:
            raise Problem("data.gov.in is busy.")
        rows = [row for row in (today if resource == market.NOW else archive) if query.get("filters[district]", query.get("filters[District]")) in (row.get("district"), row.get("District"))]
        return {"total": len(rows), "records": rows[query["offset"]:query["offset"] + size]}
    ask.asked = asked
    return ask


# ---------- official prices ----------
def test_real_prices(base, pune, number):
    base.execute("DELETE FROM price")
    ask = answers(ROWS)
    assert market.update(base, "my-key", pune, TODAY, ask=ask) == (9, "2026-12-27")
    assert [(resource, query["offset"]) for resource, query in ask.asked] == [(market.NOW, 0), (market.NOW, 10), (market.NOW, 20), (market.ARCHIVE, 0)]
    assert ask.asked[0][1] == {"api-key": "my-key", "format": "json", "limit": 1000, "offset": 0, "filters[state.keyword]": "Maharashtra", "filters[district]": "Pune"}
    found = {row["name"]: (row["low"], row["usual"], row["high"], row["day"], row["source"]) for row in market.overview(base, pune["id"], TODAY)}
    assert found["Onion"] == (5, 12.5, 20, "2026-12-27", "market") and found["Green Chilli"][1] == 35
    assert found["Lemon"][1] == 40, "it is called Lime there"
    assert found["Coriander"][:3] == (6, 8, 10), "leafy greens are counted in bundles"
    assert "Potato" in found and found["Potato"][1] == 11.5, "and not 30 as for Sweet Potato"


def old(days, **changes):
    """A row of the archive. The names of its columns are written differently."""
    day = (TODAY - timedelta(days=days)).strftime("%d/%m/%Y")
    return {"District": "Pune", "Commodity": "Onion", "Arrival_Date": day, "Min_Price": 1000 + days, "Max_Price": 3000, "Modal_Price": 2000 + days, "State": "Maharashtra", "Commodity_Code": 23, **changes}


def test_the_archive_is_read_until_the_last_known_day(base, pune, number):
    base.execute("DELETE FROM price")
    onion, archive = number("Onion"), [old(days) for days in range(1, 100)]
    ask = answers(ROWS, archive)
    assert market.update(base, "key", pune, TODAY, ask=ask) == (9 + 14, "2026-12-27")
    assert [query["offset"] for resource, query in ask.asked if resource == market.ARCHIVE] == [0, 10], "newest first, and no more than needed"
    assert ask.asked[-1][1]["sort[Arrival_Date]"] == "desc"
    assert [row["usual"] for row in market.series(base, onion, pune["id"], TODAY, 60)] == [20 + days / 100 for days in range(14, 0, -1)] + [12.5]

    later = answers([], [old(-1, Modal_Price=2500), *archive])
    assert market.update(base, "key", pune, TODAY + timedelta(days=1), ask=later) == (1, "2026-12-28"), "only what is new"
    assert market.update(base, "key", pune, TODAY, days=90, ask=answers([], archive)) == (90, "2026-12-26")
    assert len(market.series(base, onion, pune["id"], TODAY, 90)) == 91


def test_a_city_with_an_old_and_a_new_name(base):
    base.execute("DELETE FROM price")
    bengaluru = base.execute("SELECT * FROM city WHERE name = 'Bengaluru'").fetchone()
    ask = answers([], [old(2, District="Bengaluru"), old(3, District="Bengaluru Rural"), old(5, District="Bangalore")])
    assert market.update(base, "key", bengaluru, TODAY, ask=ask) == (2, "2026-12-25")
    assert [query["filters[District]"] for resource, query in ask.asked if resource == market.ARCHIVE] == ["Bengaluru", "Bangalore"]


def test_when_it_breaks_in_between(base, pune):
    base.execute("DELETE FROM price")
    archive = [old(1 + n // 4, Market=n) for n in range(100)]
    assert market.update(base, "key", pune, TODAY, ask=answers([], archive, breaks_after=3)) == (5, "2026-12-26"), "the newest are kept"
    with pytest.raises(Problem, match="busy"):
        market.update(base, "key", pune, TODAY, ask=answers([], archive, breaks_after=1))


def one(**changes):
    return {"district": "Pune", "commodity": "Onion", "arrival_date": "27/12/2026", "min_price": "1000", "max_price": "3000", "modal_price": "2000", **changes}


NAMES = {"onion": (9, "kg"), "mint(pudina)": (15, "bundle"), "bengalgramdal(chanadal)": (28, "kg")}


def test_names_are_written_in_several_ways():
    rows = [one(commodity=name) for name in ("Bengal Gram Dal(Chana Dal)", "Bengal Gram Dal (Chana Dal)", "ONION ")] + [one(district=" pune")]
    assert sorted(market.per_unit(rows, ["Pune"], NAMES)) == [(9, "2026-12-27"), (28, "2026-12-27")]


def test_several_markets_of_a_city():
    rows = [one(), one(modal_price=2400, max_price=5000), one(min_price=800, modal_price=1000), one(arrival_date="26/12/2026")]
    assert market.per_unit(rows, ["Pune"], NAMES) == {(9, "2026-12-27"): (8, 20, 50), (9, "2026-12-26"): (10, 20, 30)}


@pytest.mark.parametrize("row", [
    one(district="Punee"), one(commodity="Onion Green"), one(modal_price="NA"), one(modal_price=None), one(arrival_date="2026-12-27"), one(min_price=2500), one(modal_price=5000),
    one(min_price=15, modal_price=20, max_price=25), one(commodity="Mint(Pudina)"), {}],
    ids=["other place", "other goods", "no number", "nothing", "other date", "low above usual", "usual above high", "for one kg", "mint for 100 kg", "empty"])
def test_rows_that_do_not_count(row):
    assert market.per_unit([row], ["Pune"], NAMES) == {}


def test_messages(monkeypatch, pune):
    with pytest.raises(Problem, match="data.gov.in said: Key not authorised"):
        market.fetch("bad", market.NOW, {}, ask=lambda *_: {"error": "Key not authorised"})
    for error, message in [(urllib.error.HTTPError("", 403, "", {}, io.BytesIO()), "refused the key"), (urllib.error.HTTPError("", 429, "", {}, io.BytesIO()), "is busy"),
                           (urllib.error.HTTPError("", 502, "", {}, io.BytesIO()), "error 502"), (TimeoutError(), "cannot be reached"), (urllib.error.URLError("no route"), "cannot be reached")]:
        def fail(*_, error=error, **__):
            raise error
        monkeypatch.setattr(market.urllib.request, "urlopen", fail)
        with pytest.raises(Problem, match=message) as told:
            market.ask(market.NOW, {"api-key": "secret-key"})
        assert "secret-key" not in str(told.value)
    monkeypatch.setattr(market.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(b"<html>maintenance</html>"))
    with pytest.raises(Problem, match="cannot be reached"):
        market.ask(market.NOW, {})


# ---------- prices from people ----------
def test_reports(base, someone, number):
    pav, raj, corner = number("Pav"), someone(RAJ), someone(CORNER)

    def now():
        found = next(row for row in market.overview(base, raj["city"], TODAY) if row["id"] == pav)
        return found["low"], found["usual"], found["high"], found["source"]
    market.report(base, raj, pav, 18, TODAY)
    market.report(base, corner, pav, 20, TODAY)
    market.report(base, someone(FRESH), pav, 900, TODAY)
    assert now() == (18, 20, 900, "people"), "one wild price does not change the one in the middle"
    market.report(base, someone(FRESH), pav, 19, TODAY)
    assert now() == (18, 19, 20, "people"), "everybody has one price for a day"
    market.report(base, someone(KR), pav, 5, TODAY)
    assert now() == (18, 19, 20, "people"), "that was in another city"
    with pytest.raises(Problem):
        market.report(base, raj, pav, 0, TODAY)
    with pytest.raises(Problem):
        market.report(base, raj, 999, 5, TODAY)


def test_official_prices_win(base, pune, someone, number):
    onion, raj = number("Onion"), dict(someone(RAJ), city=pune["id"])
    base.execute("DELETE FROM price WHERE city = ?", (pune["id"],))
    market.report(base, raj, onion, 99, TODAY)
    assert market.usual(base, pune["id"], TODAY)[onion] == 99
    market.update(base, "key", pune, TODAY, ask=answers(ROWS))
    assert market.usual(base, pune["id"], TODAY)[onion] == 12.5
    market.report(base, raj, onion, 99, TODAY)
    assert market.usual(base, pune["id"], TODAY)[onion] == 12.5


# ---------- how prices change ----------
def test_change_and_cheapest(base, someone, number):
    onion, city = number("Onion"), someone(RAJ)["city"]
    base.execute("DELETE FROM price WHERE item = ?", (onion,))
    delhi = base.execute("SELECT id FROM city WHERE name = 'Delhi'").fetchone()["id"]

    def price(place, days, usual):
        base.execute("INSERT INTO price VALUES (?, ?, ?, ?, ?, ?, 'market')", (onion, place, (TODAY - timedelta(days=days)).isoformat(), usual, usual, usual))
    for days, usual in ((9, 20), (8, 25), (6, 99), (0, 30)):
        price(city, days, usual)

    def now(today=TODAY):
        return next(row for row in market.overview(base, city, today) if row["id"] == onion)
    assert (now()["change"], now()["old"], now()["cheapest"]) == (20, False, None), "compared with the last price that is at least a week old"
    price(delhi, 3, 18)
    assert (now()["cheapest"]["name"], now()["cheapest"]["usual"]) == ("Delhi", 18)
    assert now(TODAY + timedelta(days=8))["old"] and onion not in market.usual(base, city, TODAY + timedelta(days=8))


def test_moved():
    rows = [{"id": n, "change": change, "old": n == 5} for n, change in enumerate([14, 15, -40, None, 90, 80])]
    assert [row["id"] for row in market.moved(rows, [0, 1, 2, 3, 5])] == [2, 1]
