"""F111a, F111c: which words are an airport, and which event is a flight."""

from __future__ import annotations

import pytest

from themi.connectors.airports import is_airport_name, named_airport
from themi_google.travel import is_flight


@pytest.mark.parametrize(
    ("said", "code"),
    [("SFO", "SFO"), ("sfo", "SFO"), ("SFO airport", "SFO"), ("the Oakland airport", "OAK"),
     ("San Francisco International Airport", "SFO"), ("SEA", "SEA"), ("sea", ""), ("oak", ""),
     ("SFO Airport Hotel", ""), ("Reno airport", ""), ("airport", ""), ("Costco", ""),
     ("San Francisco International Airport, San Francisco, CA 94128", "")],
)  # fmt: skip
def test_named_airport(said: str, code: str) -> None:
    found = named_airport(said)
    assert (found.code if found else "") == code


def test_only_an_airport_ends_in_airport() -> None:
    assert is_airport_name("Napa County Airport")
    assert not is_airport_name("Napa County Airport Parking") and not is_airport_name("airport")


@pytest.mark.parametrize(
    ("title", "flight"),
    [("Flight to San Francisco (UA 2123)", True), ("Mom's flight UA 1532", True),
     ("flight to Burbank", True), ("Pick up Mom, flight UA 1532", False),
     ("Meet flight UA 1532", False), ("Flight lesson at 10", False), ("Dentist", False)],
)  # fmt: skip
def test_is_flight(title: str, flight: bool) -> None:
    assert is_flight(title) is flight
