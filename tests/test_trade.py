import time
from itertools import product
from random import Random

import pytest

from streeteats import market, stock, trade
from streeteats.text import Problem

from .conftest import AZADPUR, CORNER, CRAWFORD, DADAR, DELHI, FRESH, GRAINS, RAJ, SPICES, TODAY


# ---------- the cheapest plan ----------
def shop(number, prices, fee=0, min_order=0):
    return {"id": number, "fee": fee, "min_order": min_order, "prices": prices}


def bought(plan):
    return {part.supplier["id"]: sorted(part.lines) for part in plan.parts}


def test_one_delivery_can_be_cheaper_than_two():
    a, b = shop("a", {1: 10, 2: 10}, fee=30), shop("b", {1: 12, 2: 9}, fee=30)
    assert bought(trade.plan({1: 5, 2: 5}, [a, b])) == {"a": [1, 2]}
    many = trade.plan({1: 50, 2: 50}, [a, b])
    assert bought(many) == {"a": [1], "b": [2]} and many.total == 500 + 450 + 60
    assert many.alone.supplier["id"] == "a" and many.alone.total == 1030


def test_what_nobody_sells():
    found = trade.plan({1: 1, 2: 1}, [shop("a", {1: 5}), shop("b", {3: 5})])
    assert (bought(found), found.nobody, found.alone.total) == ({"a": [1]}, [2], 5)
    assert trade.plan({1: 1}, []).nobody == [1] and trade.plan({}, [shop("a", {1: 5})]).parts == []


def test_smallest_orders():
    a, b = shop("a", {1: 10, 2: 20}, min_order=100), shop("b", {1: 11, 3: 5}, min_order=60)
    # onions are cheaper at a, but b only comes for 60
    found = trade.plan({1: 4, 2: 6, 3: 4}, [a, b])
    assert bought(found) == {"a": [2], "b": [1, 3]} and not any(part.missing for part in found.parts)
    # impossible: it is said what is missing, and nothing was moved for nothing
    found = trade.plan({1: 1, 2: 6, 3: 4}, [a, b])
    assert bought(found) == {"a": [1, 2], "b": [3]} and [part.missing for part in found.parts] == [0, 40]


def test_against_every_possible_plan():
    """Small markets, where all ways to buy can be tried."""
    chance, best_found, tried = Random(5), 0, 300
    for _ in range(tried):
        shops = [shop(n, {item: chance.randint(8, 14) for item in range(5) if chance.random() < .7}, chance.choice([0, 20, 40]), chance.choice([0, 0, 60, 120])) for n in range(4)]
        needs = {item: chance.randint(1, 9) for item in range(5) if any(item in s["prices"] for s in shops)}
        possible = []
        for sellers in product(*[[s for s in shops if item in s["prices"]] for item in needs]):
            parts = {s["id"]: trade.Part(s) for s in sellers}
            for (item, amount), s in zip(needs.items(), sellers, strict=True):
                parts[s["id"]].lines[item] = (amount, s["prices"][item])
            possible.append((sum(part.missing > 0 for part in parts.values()), round(sum(part.total for part in parts.values()), 2)))
        found = trade.plan(needs, shops)
        rank = (sum(part.missing > 0 for part in found.parts), found.total)
        assert rank >= min(possible) and {item for part in found.parts for item in part.lines} == set(needs)
        assert rank[0] == min(possible)[0] or rank[0] == 1, (rank, min(possible))
        best_found += rank == min(possible)
    assert best_found / tried > .95, best_found


def test_many_suppliers_are_fast():
    chance = Random(1)
    shops = [shop(n, {item: chance.uniform(10, 20) for item in range(25) if chance.random() < .6}, 30, 200) for n in range(40)]
    started = time.perf_counter()
    assert trade.plan(dict.fromkeys(range(25), 5), shops).parts
    assert time.perf_counter() - started < 3


# ---------- orders ----------
def test_an_order_from_start_to_end(base, someone, number):
    raj, fresh, onion, tomato = someone(RAJ), someone(FRESH), number("Onion"), number("Tomato")
    before = {row["id"]: row for row in stock.listing(base, raj, TODAY)}
    new = trade.order(base, raj["id"], fresh["id"], {onion: 20, tomato: 3}, TODAY, "before eight please")
    assert {row["id"]: row for row in stock.listing(base, raj, TODAY)}[onion]["coming"] == 20
    assert trade.orders(base, fresh, ["pending"])[0]["goods"] == ["Onion", "Tomato"]
    trade.step(base, fresh, new, "confirm", TODAY)
    trade.step(base, raj, new, "arrived", TODAY)
    after = {row["id"]: row for row in stock.listing(base, raj, TODAY)}
    assert (after[onion]["amount"], after[onion]["coming"], after[onion]["paid"]) == (before[onion]["amount"] + 20, 0, 38)
    assert trade.owed(base, raj) == trade.owed(base, fresh) == 20 * 38 + 3 * 27 + 30
    trade.step(base, fresh, new, "paid", TODAY)
    found = trade.one_order(base, raj, new)
    assert (found["state"], found["paid"], found["note"], found["total"], trade.owed(base, raj)) == ("delivered", TODAY.isoformat(), "before eight please", 871, 0)


def test_goods_that_were_not_in_the_list_get_there(base, someone, number):
    dadar, pav = someone(DADAR), number("Garam Masala")
    new = trade.order(base, dadar["id"], someone(SPICES)["id"], {pav: 1}, TODAY)
    trade.step(base, dadar, new, "arrived", TODAY)
    assert [(row["name"], row["amount"], row["state"]) for row in stock.listing(base, dadar, TODAY)] == [("Garam Masala", 1, "fine")]


@pytest.mark.parametrize("amounts, seen, message", [
    ({}, None, "at least one"), ({"Onion": -5}, None, "at least one"), ({"Pav": 5}, None, "does not sell all of this"), ({"Onion": 5}, None, "delivers from ₹500. This order is only ₹190"),
    ({"Onion": 20}, {"Onion": 36}, "changed prices"), ({"Onion": 20}, {}, "changed prices")])
def test_orders_that_are_not_sent(base, someone, number, amounts, seen, message):
    raj, count = someone(RAJ), len(trade.orders(base, someone(RAJ)))
    with pytest.raises(Problem, match=message):
        trade.order(base, raj["id"], someone(FRESH)["id"], {number(name): value for name, value in amounts.items()}, TODAY,
                    seen=None if seen is None else {number(name): value for name, value in seen.items()})
    assert len(trade.orders(base, raj)) == count
    with pytest.raises(Problem, match="no such supplier"):
        trade.order(base, raj["id"], someone(CORNER)["id"], {number("Onion"): 5}, TODAY)


def test_new_prices_do_not_change_old_orders(base, someone, number):
    raj, fresh, onion = someone(RAJ), someone(FRESH), number("Onion")
    new = trade.order(base, raj["id"], fresh["id"], {onion: 20}, TODAY)
    trade.set_offers(base, fresh["id"], {onion: 99, number("Mint"): None})
    assert trade.one_order(base, raj, new)["goods"] == 760
    assert {row["name"]: row["price"] for row in trade.offers(base, fresh["id"], fresh["city"], TODAY)}["Onion"] == 99
    assert "Mint" not in {row["name"] for row in trade.offers(base, fresh["id"], fresh["city"], TODAY)}


def test_who_may_do_what(base, someone, number):
    raj, corner, fresh, crawford = someone(RAJ), someone(CORNER), someone(FRESH), someone(CRAWFORD)
    new = trade.order(base, raj["id"], fresh["id"], {number("Onion"): 20}, TODAY)
    assert trade.one_order(base, corner, new) is None and trade.one_order(base, crawford, new) is None
    for person, action in [(raj, "confirm"), (raj, "decline"), (raj, "paid"), (fresh, "arrived"), (fresh, "cancel"), (fresh, "paid"), (corner, "cancel"), (corner, "arrived"), (crawford, "confirm"), (raj, "nonsense")]:
        with pytest.raises(Problem):
            trade.step(base, person, new, action, TODAY)
    assert trade.one_order(base, raj, new)["state"] == "pending"


@pytest.mark.parametrize("steps", [["cancel", "arrived"], ["arrived", "arrived"], ["arrived", "cancel"], ["arrived", "decline"], ["decline", "arrived"], ["confirm", "confirm"], ["cancel", "confirm"], ["cancel", "decline"]])
def test_no_way_back(base, someone, number, steps):
    raj, fresh = someone(RAJ), someone(FRESH)
    new = trade.order(base, raj["id"], fresh["id"], {number("Onion"): 20}, TODAY)
    people = {"confirm": fresh, "decline": fresh, "cancel": raj, "arrived": raj}
    trade.step(base, people[steps[0]], new, steps[0], TODAY)
    amount = {row["id"]: row["amount"] for row in stock.listing(base, raj, TODAY)}
    with pytest.raises(Problem):
        trade.step(base, people[steps[1]], new, steps[1], TODAY)
    assert {row["id"]: row["amount"] for row in stock.listing(base, raj, TODAY)} == amount


@pytest.mark.parametrize("who, action, state", [(RAJ, "cancel", "cancelled"), (FRESH, "decline", "declined")])
def test_a_confirmed_order_that_never_comes(base, someone, number, who, action, state):
    raj, fresh, onion = someone(RAJ), someone(FRESH), number("Onion")
    new = trade.order(base, raj["id"], fresh["id"], {onion: 20}, TODAY)
    trade.step(base, fresh, new, "confirm", TODAY)
    assert onion not in stock.needs(stock.listing(base, raj, TODAY)), "it is on the way"
    trade.step(base, someone(who), new, action, TODAY)
    assert trade.one_order(base, raj, new)["state"] == state
    assert onion in stock.needs(stock.listing(base, raj, TODAY)), "it has to be bought somewhere else"


# ---------- reviews ----------
def test_only_after_the_delivery_and_only_once(base, someone, number):
    raj, corner, fresh = someone(RAJ), someone(CORNER), someone(FRESH)
    before = trade.ratings(base, "supplier")[fresh["id"]]
    new = trade.order(base, raj["id"], fresh["id"], {number("Onion"): 20}, TODAY)
    with pytest.raises(Problem, match="after it has arrived"):
        trade.review(base, raj, new, 5, "", TODAY)
    trade.step(base, raj, new, "arrived", TODAY)
    for person, stars in [(corner, 1), (raj, 0), (raj, 6)]:
        with pytest.raises(Problem):
            trade.review(base, person, new, stars, "", TODAY)
    trade.review(base, raj, new, 1, "Rotten.", TODAY)
    trade.review(base, raj, new, 3, " Half of it was fine. ", TODAY)
    after = trade.ratings(base, "supplier")[fresh["id"]]
    assert (before["count"], before["stars"], after["count"], after["stars"]) == (3, 5, 4, 4.5)
    assert [(row["text"], row["name"]) for row in trade.reviews(base, fresh["id"], "supplier")][0] == ("Half of it was fine.", "Raj's Mumbai Chaat")
    trade.review(base, fresh, new, 2, "Did not pay.", TODAY)
    assert trade.reviews(base, raj["id"], "stall")[0]["text"] == "Did not pay."


def test_one_friend_is_not_enough_for_the_top(base, someone):
    order = [one["name"] for one in trade.suppliers(base)]
    assert order[0] == "Fresh Farm Vegetables", "three times five stars before two times five stars"
    assert trade.fair({"count": 1, "stars": 5}, 4) < trade.fair({"count": 9, "stars": 4.8}, 4)
    assert trade.fair(None, 4.2) == pytest.approx(4.2)


def test_finding_suppliers(base, someone):
    delhi = someone(DELHI)["city"]
    assert [one["name"] for one in trade.suppliers(base, delhi)] == ["Azadpur Fresh"]
    assert {one["name"] for one in trade.suppliers(base, category="Dairy")} == {"Dadar Dairy and Bakery", "Sab Kuch Store"}
    assert trade.suppliers(base, delhi, "Dairy") == []


def test_what_a_supplier_sees_of_a_stall(base, someone):
    late, good, new = (trade.customer(base, someone(phone)["id"]) for phone in (DELHI, RAJ, DADAR))
    assert (late["delivered"], late["paid"], late["days"], late["rating"]["stars"]) == (1, 1, 9, 2)
    assert good["paid"] == good["delivered"] == 6 and good["days"] < 1.5
    assert new["delivered"] == 3


def test_figures(base, someone):
    grains, azadpur = someone(GRAINS), someone(AZADPUR)
    assert trade.turnover(base, grains, TODAY) == (8 * 92 + 6 * 88 + 5 * 138 + 60) + (15 * 52 + 10 * 36 + 60)
    assert trade.turnover(base, azadpur, TODAY, days=10) == 0
    assert market.percent(None, 5) is None and market.percent(20, 25) == 25
