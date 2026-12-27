from datetime import date, timedelta

import pytest

from streeteats.chart import picture, ticks

START, END = date(2026, 11, 27), date(2026, 12, 27)


def prices(*days, usual=20.0):
    return [{"day": (END - timedelta(days=d)).isoformat(), "low": usual * .8, "usual": usual, "high": usual * 1.2} for d in days]


@pytest.mark.parametrize("top, expected", [(39, [0, 10, 20, 30, 40]), (40, [0, 10, 20, 30, 40]), (41, [0, 20, 40, 60]), (1.7, [0, .5, 1, 1.5, 2]), (230, [0, 100, 200, 300]), (0.04, [0, .01, .02, .03, .04])])
def test_ticks(top, expected):
    assert ticks(top) == expected


def test_everything_is_inside():
    paid = [{"day": "2026-12-20", "price": 55.0}]
    found = picture(prices(*range(30, -1, -1)), paid, START, END, 860)
    assert found["marks"][0]["text"] == "₹0" and found["marks"][-1]["text"] == "₹60"
    for one in [*found["points"], *found["paid"], *found["days"]]:
        assert found["left"] <= one["x"] <= found["right"] and found["top"] <= one.get("y", found["top"]) <= found["bottom"], one
    assert found["days"][0] == {"x": found["right"], "text": "27 Dec"}
    assert found["points"][-1] == {"x": found["right"], "y": found["last"]["y"], "day": "27 Dec", "usual": "₹20", "range": "₹16 to ₹24", "paid": None}
    assert next(p for p in found["points"] if p["day"] == "20 Dec")["paid"] == "₹55"


def test_a_sunday_is_bridged_and_a_long_gap_is_not():
    found = picture(prices(30, 29, 27, 10, 9, 5), [], START, END, 860)
    assert found["line"].count("M") == found["band"].count("M") == found["band"].count("Z") == 2


def test_little_and_nothing():
    assert picture([], [], START, END, 860) is None
    alone = picture(prices(3), [], START, END, 360)
    assert alone["line"] == "" and alone["last"] and len(alone["points"]) == 1
    only_paid = picture([], [{"day": "2026-12-20", "price": 5.0}], START, END, 360)
    assert only_paid["last"] is None and len(only_paid["paid"]) == 1
