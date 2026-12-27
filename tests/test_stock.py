from datetime import timedelta
from threading import Thread

import pytest

from streeteats import db, stock
from streeteats.text import Problem

from .conftest import DADAR, RAJ, TODAY


@pytest.fixture
def raj(someone):
    return someone(RAJ)


def row(base, stall, item):
    return next(one for one in stock.listing(base, stall, TODAY) if one["id"] == item)


def test_use_waste_and_buy(base, raj, number):
    potato = number("Potato")
    before = row(base, raj, potato)
    stock.change(base, raj["id"], potato, 2, "used", TODAY)
    stock.change(base, raj["id"], potato, 1.5, "wasted", TODAY)
    stock.change(base, raj["id"], potato, 10, "bought", TODAY, 21)
    after = row(base, raj, potato)
    assert after["amount"] == before["amount"] + 6.5
    assert (after["wasted"], after["paid"], after["lost"], after["value"]) == (1.5, 21, 31.5, after["amount"] * 21)
    assert [(one["reason"], one["change"], one["price"]) for one in stock.history(base, raj["id"], 3)] == [("bought", 10, 21), ("wasted", -1.5, None), ("used", -2, None)]


@pytest.mark.parametrize("amount, reason, price, message", [
    (1000, "used", None, "There is only 22 left"), (0, "used", None, "more than zero"), (-3, "bought", None, "more than zero"), (float("nan"), "used", None, "more than zero"),
    (1, "bought", -5, "more than zero"), (1, "delivered", None, "Choose used"), (1, "", None, "Choose used")])
def test_what_is_not_possible(base, raj, number, amount, reason, price, message):
    with pytest.raises(Problem, match=message):
        stock.change(base, raj["id"], number("Potato"), amount, reason, TODAY, price)
    assert row(base, raj, number("Potato"))["amount"] == 22


def test_not_in_the_list(base, raj, number):
    with pytest.raises(Problem, match="not in your stock"):
        stock.change(base, raj["id"], number("Ice"), 1, "bought", TODAY)


def test_everything_can_be_used_up(base, raj, number):
    for _ in range(3):  # 0.1 + 0.1 + 0.1 is not 0.3 for a computer
        stock.change(base, raj["id"], number("Salt"), 0.1, "used", TODAY)
    stock.change(base, raj["id"], number("Salt"), 2.7, "used", TODAY)
    assert row(base, raj, number("Salt"))["state"] == "empty"


def test_evening_count(base, raj, number):
    onion, tomato, mint = number("Onion"), number("Tomato"), number("Mint")
    assert stock.count(base, raj["id"], {onion: 1, tomato: 6, mint: 6}, TODAY, "used") == 2
    assert {(one["item"], one["change"], one["reason"]) for one in stock.history(base, raj["id"], 2)} == {(onion, -2.5, "used"), (tomato, 2, "counted")}
    with pytest.raises(Problem):
        stock.count(base, raj["id"], {mint: 1, onion: -1}, TODAY)
    assert row(base, raj, mint)["amount"] == 6


def test_how_long_it_lasts(base, someone, number):
    stall, item = someone(DADAR), number("Pav")
    stock.keep(base, stall["id"], item, 5, 50)
    stock.count(base, stall["id"], {item: 50}, TODAY - timedelta(days=4))
    assert row(base, stall, item)["lasts"] is None, "nothing was used yet"
    for days in (4, 3, 2, 1):
        stock.change(base, stall["id"], item, 8, "used", TODAY - timedelta(days=days))
    found = row(base, stall, item)
    assert (found["amount"], found["a_day"], found["lasts"]) == (18, 8, 2.25)
    stock.change(base, stall["id"], item, 6, "used", TODAY)
    assert row(base, stall, item)["a_day"] == 8, "today is not over yet"


def test_needs(base, raj, number):
    needs = stock.needs(stock.listing(base, raj, TODAY))
    assert number("Pav") not in needs, "20 packs are on the way"
    assert needs[number("Onion")] == 21.5 and needs[number("Curd")] == 4.5 and number("Potato") not in needs


@pytest.mark.parametrize("amount, unit, bought", [(1.6, "kg", 2), (1.5, "kg", 1.5), (0.1, "litre", 0.5), (2.2, "bundle", 3), (3, "pack", 3), (0, "kg", 0.5), (0.1 + 0.2 + 0.2, "kg", 0.5)])
def test_whole(amount, unit, bought):
    assert stock.whole(amount, unit) == bought


@pytest.mark.parametrize("low, full", [(-1, 5), (6, 5), (0, 0), (float("nan"), 5)])
def test_limits(base, raj, number, low, full):
    with pytest.raises(Problem):
        stock.keep(base, raj["id"], number("Onion"), low, full)


def test_no_change_gets_lost(market, base, raj, number):
    """Somebody at the stall and somebody at home at the same moment."""
    potato, wrong = number("Potato"), []
    stock.count(base, raj["id"], {potato: 100}, TODAY)

    def use():
        connection = db.connect(market.config["DATABASE"])
        try:
            for _ in range(20):
                stock.change(connection, raj["id"], potato, 1, "used", TODAY)
        except Exception as error:  # would get lost in a thread
            wrong.append(error)
        connection.close()
    people = [Thread(target=use) for _ in range(5)]
    [one.start() for one in people], [one.join() for one in people]
    assert not wrong and row(base, raj, potato)["amount"] == 0
