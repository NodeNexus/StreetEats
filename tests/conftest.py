"""A made-up market on a fixed day, and visitors who use the pages like a browser: they read them, fill in the forms and press the buttons."""
import re
from datetime import date
from html.parser import HTMLParser

import pytest

from streeteats import create_app, db, sample

TODAY = date(2026, 12, 27)
RAJ, CORNER, DADAR, DELHI = (f"000000000{n}" for n in range(1, 5))
FRESH, CRAWFORD, GRAINS, SPICES, DAIRY, KUCH, AZADPUR, KR = (f"{n:010d}" for n in range(11, 19))
EMPTY = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Page(HTMLParser):
    """Reads a page and complains about what a browser would silently repair, or what the rules for contents (CSP) forbid."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.open, self.ids, self.labels, self.links, self.forms, self.fields, self.words, self.wrong = [], [], [], [], [], [], [], []
        self.feed(html)
        self.close()
        if self.open:
            self.wrong.append(f"never closed: {self.open}")
        self.wrong += [f"id twice: {one}" for one in {one for one in self.ids if self.ids.count(one) > 1}]
        self.wrong += [f"no label: {field}" for field in self.fields if not field["labelled"] and field.get("id") not in self.labels]
        self.wrong += [f"label for nothing: {one}" for one in self.labels if one not in self.ids]
        self.text = re.sub(r"\s+", " ", " ".join(self.words)).strip()

    def handle_starttag(self, tag, pairs):
        attributes = dict(pairs)
        self.wrong += [f"not allowed: {tag} {name}" for name in attributes if name == "style" or name.startswith("on")]
        if tag == "script" and "src" not in attributes:
            self.wrong.append("a script inside the page")
        if "id" in attributes:
            self.ids.append(attributes["id"])
        if tag == "label" and "for" in attributes:
            self.labels.append(attributes["for"])
        if tag == "a":
            self.links.append(attributes["href"])
        if tag == "form":
            self.forms.append({"action": attributes.get("action", ""), "method": attributes.get("method", "get"), "values": {}, "buttons": [], "places": list(self.ids)})
        elif self.forms and "form" in self.open:
            form, name = self.forms[-1], attributes.get("name")
            if tag == "input" and name and (attributes.get("type") != "radio" or "checked" in attributes):
                form["values"][name] = attributes.get("value", "")
            elif tag in ("select", "textarea"):
                form["values"][name] = ""
                self.current = name
            elif tag == "option" and ("selected" in attributes or form["values"][self.current] == "" and not form.get(self.current)):
                form["values"][self.current], form[self.current] = attributes.get("value", ""), "selected" in attributes
            elif tag == "button":
                form["buttons"].append({"name": name, "value": attributes.get("value", ""), "text": ""})
        if tag in ("input", "select", "textarea") and attributes.get("type") != "hidden":
            self.fields.append({"tag": tag, "name": attributes.get("name"), "id": attributes.get("id"), "labelled": "label" in self.open})
        if tag not in EMPTY:
            self.open.append(tag)

    def handle_startendtag(self, tag, pairs):
        if "svg" not in self.open and tag not in EMPTY:
            self.wrong.append(f"<{tag}/> closes nothing in HTML")

    def handle_endtag(self, tag):
        if not self.open or self.open.pop() != tag:
            self.wrong.append(f"</{tag}> at the wrong place, line {self.getpos()[0]}")

    def handle_data(self, data):
        self.words.append(data)
        if "button" in self.open and self.forms and self.forms[-1]["buttons"]:
            self.forms[-1]["buttons"][-1]["text"] += data.strip()
        if "textarea" in self.open:
            self.forms[-1]["values"][self.current] += data


class Visitor:
    def __init__(self, app, phone: str | None = None):
        self.browser, self.page, self.address = app.test_client(), None, "/"
        if phone:
            self.get("/login")
            self.press("Log in", phone=phone, password=sample.PASSWORD)

    def get(self, address: str, code: int = 200) -> Page:
        return self._show(self.browser.get(address, headers={"Referer": f"http://localhost{self.address}"}), code)

    def press(self, button: str, code: int = 200, at: str | None = None, **values) -> Page:
        """Fills in the form with this button and sends it. at: the id of the part of the page that the form belongs to."""
        found = [(form, one) for form in self.page.forms for one in form["buttons"] if one["text"] == button and (at is None or form["places"][-1] == at)]
        assert found, f"no button {button!r} on {self.address}: {[one['text'] for form in self.page.forms for one in form['buttons']]}"
        form, pressed = found[0]
        values = {name.replace("_", "-") if name.split("_")[-1].isdigit() else name: value for name, value in values.items()}
        assert not (unknown := values.keys() - form["values"].keys() - {"stars"}), f"no field {unknown} in {form}"
        data = {**form["values"], **values, **({pressed["name"]: pressed["value"]} if pressed["name"] else {})}
        address = form["action"] or self.address
        headers = {"Referer": f"http://localhost{self.address}", "Origin": "http://localhost"}
        if form["method"] == "get":
            return self._show(self.browser.get(address.split("?")[0], query_string=data, headers=headers), code)
        return self._show(self.browser.post(address, data=data, headers=headers), code)

    def _show(self, answer, code: int) -> Page:
        while answer.status_code in (302, 303):
            answer = self.browser.get(answer.headers["Location"].split("#")[0])
        assert answer.status_code == code, (answer.request.path, answer.status_code, Page(answer.text).text[:300])
        self.address = answer.request.full_path.rstrip("?")
        self.page = Page(answer.text)
        assert not self.page.wrong, (self.address, self.page.wrong[:5])
        return self.page

    def sees(self, *texts: str) -> bool:
        for text in texts:
            assert text in self.page.text, f"{text!r} is not on {self.address}: {self.page.text}"
        return True


@pytest.fixture(scope="session")
def _market(tmp_path_factory):
    """The sample market is made once; every test gets a copy of the file."""
    folder = tmp_path_factory.mktemp("market")
    create_app(folder, made_up=True, TODAY=TODAY)
    return (folder / "sample.db").read_bytes()


@pytest.fixture
def market(_market, tmp_path):
    (tmp_path / "streeteats.db").write_bytes(_market)
    return create_app(tmp_path, TODAY=TODAY, TESTING=True)


@pytest.fixture
def empty(tmp_path):
    return create_app(tmp_path, TODAY=TODAY, TESTING=True)


@pytest.fixture
def base(market):
    """The database of the made-up market."""
    connection = db.connect(market.config["DATABASE"])
    yield connection
    connection.close()


@pytest.fixture
def someone(base):
    def find(phone: str):
        return base.execute("SELECT * FROM account WHERE phone = ?", (phone,)).fetchone()
    return find


@pytest.fixture
def number(base):
    """The number of an item by its name."""
    return {row["name"]: row["id"] for row in base.execute("SELECT id, name FROM item")}.__getitem__
