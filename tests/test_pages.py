"""What people see and do, from their first visit on."""
import re

import pytest

from streeteats import sample, stock

from .conftest import CORNER, DADAR, DELHI, FRESH, GRAINS, KR, RAJ, TODAY, Visitor


@pytest.mark.parametrize("phone", [None, RAJ, DADAR, FRESH, KR], ids=["nobody", "stall", "stall without a list", "supplier", "supplier without orders"])
def test_every_link_works(market, phone):
    visitor, seen, waiting = Visitor(market, phone), set(), ["/"]
    while waiting and len(seen) < 150:
        address = waiting.pop(0)
        if address in seen:
            continue
        seen.add(address)
        links = visitor.get(address).links if not address.startswith("/static/") else []
        assert (phone is None) == address.startswith(("/login", "/join")) or not visitor.address.startswith("/login"), address
        waiting += [link.split("#")[0] for link in links if link.startswith("/") and link.split("#")[0] not in seen]
        assert all(link.startswith(("/", "#", "tel:", "https://wa.me/91", "https://www.data.gov.in/")) for link in links), links
    assert len(seen) > 25


def test_the_whole_story(empty):
    supplier, stall = Visitor(empty), Visitor(empty)
    # a supplier joins and fills in prices
    supplier.get("/")
    supplier.sees("Know what you have")
    supplier.get("/join?role=supplier")
    supplier.press("Join", name="Good Goods", city="9", area="Vashi", min_order="100", fee="20", hours="5", phone="9876500001", password="long enough")
    supplier.sees("Start with what you sell")
    supplier.press("Save my prices", 400, price_9="30", price_10="cheap")
    assert supplier.sees("“cheap” is not a number") and supplier.page.forms[-1]["values"]["price-9"] == "30", "what was typed stays"
    supplier.press("Save my prices", price_9="30", price_10="20,50")
    supplier.sees("Your prices are saved")

    # a stall joins, writes down what it has and gets a warning
    stall.get("/join?role=stall")
    stall.press("Join", name="Asha's Vada Pav", city="9", area="Dadar", phone="9876500002", password="long enough")
    stall.press("Add", item="9", amount="2", low="3", full="10")
    stall.press("Add", item="10", amount="12", low="5", full="20")
    stall.sees("Onion", "2 kg low", "12 kg")
    stall.get("/")
    stall.sees("Running low", "2 kg left")

    # the shopping list, an order, and the answer of the supplier
    stall.get("/shopping")
    stall.sees("The cheapest way: ₹260 from one supplier", "Good Goods")
    stall.press("Calculate again", amount_9="8", add="10")
    stall.sees("₹424")
    stall.press("Order for ₹424", note="Gate 3 please")
    stall.sees("Order 1 is sent", "Order 1 at Good Goods", "Gate 3 please")
    supplier.get("/")
    supplier.sees("New orders", "Asha's Vada Pav", "₹424")
    supplier.press("Confirm")
    supplier.sees("This is the first order of this stall", "98765 00002")

    # it arrives, is in the stock, gets paid, and both say how it was
    stall.get("/")
    stall.press("It has arrived")
    stall.sees("The goods are in your stock now", "How was it?")
    stall.press("Send", stars="4", text="Good onions")
    stall.sees("Your review")
    stall.get("/stock")
    stall.sees("10 kg", "20 kg")
    supplier.get("/orders/1")
    supplier.sees("What Asha's Vada Pav says about you", "Good onions")
    supplier.press("It is paid")
    supplier.press("Send", stars="5")
    stall.get("/orders/1")
    stall.sees("paid 27 Dec", "What Good Goods says about you")
    stall.get("/suppliers/1")
    stall.sees("4.0", "Good onions")

    # in the evening
    stall.get("/stock/evening")
    stall.press("Save", left_9="6,5", left_10="20")
    stall.sees("1 item changed. Good night!")
    stall.get("/stock")
    stall.sees("6.5 kg", "used −3.5 kg")


def test_booking(market):
    visitor = Visitor(market, RAJ)
    visitor.get("/stock")
    visitor.press("Used", at="item-10", amount="2")
    visitor.sees("Potato: saved.", "20 kg")
    visitor.press("Used", at="item-10", amount="200")
    visitor.sees("There is only 20 left")
    visitor.press("Used", at="item-10", amount="")
    visitor.sees("Please fill in “amount”")
    visitor.press("Bought", at="item-10", amount="5", price="21")
    visitor.press("This is what I have", at="item-10", amount="24.5")
    visitor.sees("24.5 kg", "counted −0.5 kg", "bought +5 kg")
    visitor.press("Thrown away", at="item-10", amount="1")
    visitor.sees("Thrown away in two weeks: 1 kg, about ₹21")
    visitor.press("Save", at="item-10", low="30", full="50")
    visitor.sees("23.5 kg low")
    visitor.press("Take it off my list", at="item-10")
    visitor.sees("Potato is not in your list any more")
    assert "item-10" not in visitor.page.ids


def test_shopping_in_parts(market, base, someone, number):
    visitor = Visitor(market, RAJ)
    visitor.get("/shopping")
    visitor.sees("Everything from Sab Kuch Store would cost")
    needs = stock.needs(stock.listing(base, someone(RAJ), TODAY))
    first = next(form for form in visitor.page.forms if "supplier" in form["values"])
    visitor.press(first["buttons"][0]["text"])
    ordered = {int(name[7:]) for name in first["values"] if name.startswith("amount-")}
    assert visitor.address.startswith("/shopping?")
    assert {int(one) for one in re.findall(r"amount-(\d+)=", visitor.address)} == set(needs) - ordered
    visitor.press(next(form for form in visitor.page.forms if "supplier" in form["values"])["buttons"][0]["text"])
    assert visitor.address.startswith("/orders/")
    visitor.get("/shopping")
    visitor.sees("Nothing is running low")


def test_prices_change_while_somebody_is_choosing(market):
    stall, supplier = Visitor(market, RAJ), Visitor(market, FRESH)
    stall.get("/suppliers/5")
    supplier.get("/offers")
    supplier.press("Save my prices", price_9="45")
    stall.press("Send the order", 400, amount_9="20")
    stall.sees("has changed prices in the meantime")
    assert stall.page.forms[-1]["values"]["amount-9"] == "20", "what was typed stays"
    stall.press("Send the order")
    stall.sees("₹900", "₹930")


def test_smallest_order(market):
    stall = Visitor(market, RAJ)
    stall.get("/suppliers/5")
    stall.press("Send the order", 400, amount_9="2")
    stall.sees("delivers from ₹500. This order is only ₹76")
    stall.press("Send the order", 400, amount_9="a few")
    stall.sees("“a few” is not a number")


def test_nobody_sees_the_orders_of_others(market, base):
    raj, corner, grains, nobody = Visitor(market, RAJ), Visitor(market, CORNER), Visitor(market, GRAINS), Visitor(market)
    raj.get("/orders/1")
    corner.get("/orders/1", 404)
    grains.get("/orders/1", 404)
    nobody.get("/orders/1")
    assert nobody.address.startswith("/login")
    before = [tuple(row) for row in base.execute("SELECT * FROM orders")]
    for visitor in (corner, grains):
        for action in ("cancel", "confirm", "arrived", "paid", "review", "delete"):
            visitor.browser.post(f"/orders/15/{action}" if visitor is grains else f"/orders/14/{action}", data={"stars": 1})
    assert [tuple(row) for row in base.execute("SELECT * FROM orders")] == before


def test_each_role_has_its_own_pages(market):
    supplier, stall = Visitor(market, FRESH), Visitor(market, RAJ)
    for address in ("/stock", "/stock/evening", "/shopping"):
        supplier.get(address, 404)
    stall.get("/offers", 404)
    assert supplier.browser.post("/suppliers/6", data={"amount-9": "50", "price-9": "35"}).status_code == 404
    assert Visitor(market).browser.post("/suppliers/6", data={"amount-9": "50", "price-9": "35"}).status_code == 404


def test_phone_numbers_are_only_for_partners(market):
    visitor = Visitor(market)
    for address in ("/", "/suppliers?city=all", "/suppliers/5", "/prices/9"):
        assert "00000 000" not in visitor.get(address).text and FRESH not in visitor.browser.get(address).text


def test_prices_page(market, base):
    visitor = Visitor(market)
    visitor.get("/prices?city=4")
    visitor.sees("Wholesale prices in Delhi", "Onion", "Cheapest city")
    visitor.get("/prices/9?city=4&days=90")
    visitor.sees("Onion", "in Delhi", "All numbers", "Azadpur Fresh")
    assert "What you paid" not in visitor.page.text
    raj = Visitor(market, RAJ)
    raj.get("/prices/9")
    raj.sees("What you paid", "Crawford Greens")
    raj.get("/prices?item=45")
    raj.press("Tell the others in Mumbai", price="19")
    raj.sees("Thank you!", "₹19", "told by people")
    raj.press("Tell the others in Mumbai", price="-1")
    raj.sees("more than zero")


@pytest.mark.parametrize("address", ["/prices/999", "/suppliers/1", "/suppliers/999", "/orders/x", "/nothing", "/prices?item=999"])
def test_not_there(market, address):
    Visitor(market).get(address, 404)


@pytest.mark.parametrize("address, sees", [("/shopping?amount-9=abc", "“abc” is not a number"), ("/shopping?amount-9=-4", "cannot be below zero"), ("/shopping?amount-999=4&add=998", "The list is empty"),
                                            ("/shopping?amount-9=", "The list is empty"), ("/prices?city=abc", "Wholesale prices in Mumbai"), ("/suppliers?category=Cars", "Fresh Farm Vegetables")])
def test_strange_addresses(market, address, sees):
    visitor = Visitor(market, RAJ)
    visitor.get(address)
    visitor.sees(sees)


def test_official_prices_button(market, monkeypatch):
    asked = []
    monkeypatch.setattr("streeteats.market.update", lambda db, key, city, today: asked.append((key, city["name"])) or (12, "2026-12-26"))
    visitor = Visitor(market, RAJ)
    assert "Get the official prices" not in visitor.get("/prices").text and visitor.browser.post("/prices/update").status_code == 404
    market.config["MARKET_KEY"] = "my-key"
    visitor.get("/prices")
    visitor.press("Get the official prices for Mumbai")
    visitor.sees("12 official prices for Mumbai, the newest from 26 Dec")
    visitor.press("Get the official prices for Mumbai")
    assert visitor.sees("fetched a few minutes ago") and asked == [("my-key", "Mumbai")]
    assert "my-key" not in visitor.browser.get("/prices").text


def test_headers_and_errors(market, monkeypatch):
    answer = market.test_client().get("/")
    assert "default-src 'self'" in answer.headers["Content-Security-Policy"] and answer.headers["Cache-Control"] == "no-store"
    assert market.test_client().post("/login", data={"phone": "1" * 300_000}).status_code == 413
    market.config.update(TESTING=False)
    monkeypatch.setattr("streeteats.market.overview", lambda *_: 1 / 0)
    answer = market.test_client().get("/")
    assert answer.status_code == 500 and "It was written down" in answer.text and "ZeroDivision" not in answer.text


def test_the_sample_market_says_so(tmp_path):
    from streeteats import create_app
    app = create_app(tmp_path, made_up=True, TODAY=TODAY, TESTING=True)
    visitor = Visitor(app)
    visitor.get("/")
    visitor.press("Look around as a supplier")
    visitor.sees("A made-up market to look around in", "Fresh Farm Vegetables", "New orders")
    assert Visitor(app, DELHI).sees("Delhi Street Kitchen") and sample.PASSWORD
