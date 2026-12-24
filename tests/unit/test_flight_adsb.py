"""FL9: the adsb.lol connector: one plane by its address, not heard, over the day's limit."""

from __future__ import annotations

import httpx
import pytest

from tests.fakes.flights import FakeFlights, plane
from themi.connectors.flights import FlightError
from themi.connectors.flights.adsb import AdsbClient
from themi.storage.secrets import Secret


async def test_a_plane_by_its_address() -> None:
    fake = FakeFlights()
    fake.track("a1b2c3", plane("ground", 12.5))
    found = await fake.adsb_client().position("A1B2C3")
    assert found is not None and found.on_ground and found.alt_ft is None
    assert found.speed_kt == 12.5 and found.lat == 37.62
    assert fake.adsb_asked == ["a1b2c3"]
    assert await fake.adsb_client().position("ffffff") is None  # nobody hears it


async def test_the_days_limit_and_bad_answers() -> None:
    fake = FakeFlights()
    fake.adsb_limited = True
    with pytest.raises(FlightError, match="used up"):
        await fake.adsb_client().position("a1b2c3")
    with pytest.raises(FlightError, match="isn't a plane's address"):
        await fake.adsb_client().position("UA1532")

    def odd(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"msg": "No error"})

    client = AdsbClient(base_url="https://adsb.fake", transport=httpx.MockTransport(odd))
    with pytest.raises(FlightError, match="wrong shape"):
        await client.position("a1b2c3")


async def test_a_key_goes_in_its_header() -> None:
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("x-api-key", ""))
        return httpx.Response(200, json={"ac": [], "msg": "No error"})

    client = AdsbClient(
        base_url="https://adsb.fake", api_key=Secret("k"), transport=httpx.MockTransport(answer)
    )
    assert await client.position("a1b2c3") is None
    assert seen == ["k"]
