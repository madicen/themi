"""FL5: what code checks in a flight the model read out of an email."""

from __future__ import annotations

from datetime import date

from themi_home.flight_find import checked, looks_like_flights, numbers_in

TODAY = date(2026, 10, 21)
TEXT = "Flight UA 1532 departs ORD on October 22. Rebooked from UA1530."


def raw(**fields: object) -> dict[str, object]:
    return {"number": "UA 1532", "date": "2026-10-22", "from": "ord", "to": "SFO",
            "passengers": ["  Linda   Smith "], "bags": 1, "assistance": False,
            "replaces": "", **fields}  # fmt: skip


def test_numbers_in_needs_a_real_airline() -> None:
    assert numbers_in(TEXT) == {"UA1532", "UA1530"}
    assert numbers_in("PO 1234, ID 5521, order 12") == set()


def test_a_flighty_email() -> None:
    assert looks_like_flights("Your itinerary", "UA 1532")
    assert not looks_like_flights("Your order", "UA 1532")  # no flight words
    assert not looks_like_flights("Your flight", "no number here")


def test_checked_cleans_a_good_one() -> None:
    assert checked(raw(), TEXT, TODAY) == {
        "number": "UA1532", "day": "2026-10-22", "from": "ORD", "to": "SFO",
        "passengers": ["Linda Smith"], "bag": True, "assistance": False, "replaces": "",
    }  # fmt: skip
    assert checked(raw(bags=-1), TEXT, TODAY)["bag"] is None  # type: ignore[index]
    assert checked(raw(bags=0), TEXT, TODAY)["bag"] is False  # type: ignore[index]
    assert checked(raw(replaces="UA 1530"), TEXT, TODAY)["replaces"] == "UA1530"  # type: ignore[index]


def test_checked_throws_away_what_isnt_so() -> None:
    assert checked(raw(number="UA 9999"), TEXT, TODAY) is None  # not in the email
    assert checked(raw(number="ZZ 12"), "ZZ 12 flight", TODAY) is None  # no such airline
    assert checked(raw(number="banana"), TEXT, TODAY) is None
    assert checked(raw(date="2026-10-01"), TEXT, TODAY) is None  # gone
    assert checked(raw(date="2028-01-01"), TEXT, TODAY) is None  # too far
    assert checked(raw(date="soon"), TEXT, TODAY) is None
    assert checked(raw(**{"from": "Chicago"}), TEXT, TODAY)["from"] == ""  # type: ignore[index]
