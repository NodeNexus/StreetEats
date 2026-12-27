import time

import pytest

from streeteats import accounts
from streeteats.text import Problem

from .conftest import FRESH, RAJ, Visitor


@pytest.mark.parametrize("written", ["9876543210", "98765 43210", "+91 98765-43210", "+919876543210", "0091 9876543210", "09876543210", " (98765) 43210 "])
def test_phone_numbers(written):
    assert accounts.ten_digits(written) == "9876543210"


@pytest.mark.parametrize("written", ["", "12345", "98765432101", "98765abcde", "+44 9876543210", "９８７６５４３２１０"])
def test_no_phone_numbers(written):
    with pytest.raises(Problem, match="ten digits"):
        accounts.ten_digits(written)


def test_join_as_a_stall(empty):
    visitor = Visitor(empty)
    visitor.get("/join?role=stall")
    visitor.press("Join", 400, name="Anita's Momos", city="8", area="Hazratganj", phone="98765 43210", password="short")
    assert visitor.sees("at least 8 characters") and visitor.page.forms[-1]["values"]["name"] == "Anita's Momos", "what was typed stays"
    visitor.press("Join", password="long enough")
    assert visitor.address == "/stock" and visitor.sees("Welcome!", "Anita's Momos")
    visitor.press("Log out")
    visitor.get("/join?role=supplier")
    visitor.press("Join", 400, name="Another", city="1", phone="+91 9876543210", password="long enough")
    assert visitor.sees("already an account")


@pytest.mark.parametrize("wrong, message", [
    ({"name": " x "}, "give a name"), ({"city": ""}, "choose a city"), ({"city": "99"}, "choose a city"), ({"phone": "12"}, "ten digits"), ({"fee": "-5"}, "below zero"),
    ({"min_order": "lots"}, "below zero"), ({"hours": "0"}, "1 to 240"), ({"hours": "900"}, "1 to 240")])
def test_join_with_mistakes(empty, wrong, message):
    visitor = Visitor(empty)
    visitor.get("/join?role=supplier")
    visitor.press("Join", 400, **{"name": "Good Goods", "city": "1", "phone": "9876543210", "password": "long enough", **wrong})
    assert visitor.sees(message)


def test_profile(market):
    visitor = Visitor(market, FRESH)
    visitor.get("/profile")
    visitor.press("Save", name="Fresher Farm", min_order="1,500", fee="0", hours="", about="<script>alert(1)</script>")
    visitor.sees("Saved.", "Fresher Farm")
    visitor.get("/suppliers/5")
    assert visitor.sees("Fresher Farm", "Smallest order ₹1,500", "Delivery free", "24 hours", "<script>alert(1)</script>"), "shown as text, not run"


def test_a_new_password_logs_out_the_others(market):
    phone, computer = Visitor(market, RAJ), Visitor(market, RAJ)
    phone.get("/profile")
    phone.press("Change", 400, old="wrong", new="something new")
    phone.sees("old password is wrong")
    phone.press("Change", old="streeteats", new="something new")
    assert phone.sees("Saved.", "Raj's Mumbai Chaat")
    computer.get("/profile")
    assert computer.address.startswith("/login"), "the old login does not count any more"
    computer.press("Log in", 400, phone=RAJ, password="streeteats")
    computer.press("Log in", phone=RAJ, password="something new")
    assert computer.sees("Raj's Mumbai Chaat")


def test_guessing_passwords(market, base, monkeypatch):
    visitor = Visitor(market)
    visitor.get("/login")
    for _ in range(5):
        visitor.press("Log in", 400, phone=RAJ, password="guess")
        visitor.sees("Phone number or password is wrong")
    visitor.press("Log in", 400, phone=RAJ, password="streeteats")
    assert visitor.sees("Too many wrong passwords"), "also the right one is refused now, so guessing on does not help"
    visitor.press("Log in", phone=FRESH, password="streeteats")
    now = time.time()
    monkeypatch.setattr(accounts.time, "time", lambda: now + 601)
    Visitor(market, RAJ).sees("Raj's Mumbai Chaat")
    assert base.execute("SELECT COUNT(*) FROM failed_login").fetchone()[0] == 0


def test_a_login_does_not_tell_who_has_an_account(market):
    visitor, told = Visitor(market), []
    visitor.get("/login")
    for phone in (RAJ, "9999999999"):
        visitor.press("Log in", 400, phone=phone, password="guess")
        told.append(visitor.page.text.replace(phone, ""))
    assert told[0] == told[1]


@pytest.mark.parametrize("then, lands", [("/prices/9?days=90", "/prices/9?days=90"), ("//evil.example", "/"), ("/\\evil.example", "/"), ("https://evil.example", "/"), ("", "/")])
def test_where_a_login_leads(market, then, lands):
    visitor = Visitor(market)
    visitor.get("/login")
    visitor.page.forms[-1]["values"]["then"] = then
    visitor.press("Log in", phone=RAJ, password="streeteats")
    assert visitor.address == lands


def test_back_to_the_wanted_page(market):
    visitor = Visitor(market)
    visitor.get("/shopping?amount-9=5")
    assert visitor.address.startswith("/login")
    visitor.press("Log in", phone=RAJ, password="streeteats")
    assert visitor.address == "/shopping?amount-9=5"


def test_the_cookie(market):
    answer = market.test_client().post("/login", data={"phone": RAJ, "password": "streeteats"})
    cookie = answer.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Secure" not in cookie
    assert "scrypt" not in cookie


@pytest.mark.parametrize("headers, code", [
    ({"Origin": "http://localhost"}, 302), ({"Sec-Fetch-Site": "same-origin", "Origin": "https://streeteats.example"}, 302), ({}, 302),
    ({"Origin": "https://evil.example"}, 403), ({"Origin": "null"}, 403), ({"Sec-Fetch-Site": "cross-site"}, 403), ({"Sec-Fetch-Site": "same-site", "Origin": "http://localhost"}, 403)])
def test_forms_of_other_websites(market, headers, code):
    visitor = Visitor(market, RAJ)
    assert visitor.browser.post("/stock/9", data={"what": "used", "amount": "1"}, headers=headers).status_code == code
