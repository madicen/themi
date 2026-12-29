"""IN10a: only the public internet is fetched from a link someone pasted (`themi.public`)."""

from __future__ import annotations

import httpx
import pytest

from tests.fakes.public_site import PUBLIC, FakePublicSites
from themi.public import Answered, NotPublic, Refused, TooBig, are_public

LINK = "https://school.example/cal.ics?key=secret"


async def test_the_connection_goes_to_the_address_that_was_checked() -> None:
    sites = FakePublicSites()
    sites.has(LINK, b"hello")
    assert await sites.public().get(LINK, most=100) == b"hello"
    (asked,) = sites.asked
    assert asked.url.host == PUBLIC and asked.headers["host"] == "school.example"
    assert asked.extensions["sni_hostname"] == "school.example"  # whose certificate it must have


@pytest.mark.parametrize(
    "address",
    [
        "192.168.1.1", "10.0.0.5", "127.0.0.1", "169.254.169.254", "100.100.1.1", "0.0.0.0",
        "::1", "fd00::5", "fe80::1", "::ffff:192.168.1.1", "64:ff9b::c0a8:101",
    ],
)  # fmt: skip
async def test_nothing_at_home_is_fetched(address: str) -> None:
    sites = FakePublicSites()
    host = f"[{address}]" if ":" in address else address
    for url in (f"http://{host}/cal.ics", LINK):
        sites.addresses["school.example"] = [PUBLIC, address]  # one of several is enough
        with pytest.raises(NotPublic):
            await sites.public().get(url, most=100)
    assert not sites.asked


async def test_a_redirect_into_the_home_is_refused() -> None:
    sites = FakePublicSites()
    sites.has(LINK, status=302, location="https://nas.school.example/admin")
    sites.addresses["nas.school.example"] = ["192.168.1.20"]
    with pytest.raises(NotPublic):
        await sites.public().get(LINK, most=100)
    assert len(sites.asked) == 1


async def test_redirects_are_followed_but_not_for_ever_or_out_of_encryption() -> None:
    sites = FakePublicSites()
    sites.has(LINK, status=301, location="/moved.ics")
    sites.has("https://school.example/moved.ics", b"there")
    assert await sites.public().get(LINK, most=100) == b"there"
    sites.has("https://school.example/moved.ics", status=302, location=LINK)
    with pytest.raises(Refused, match="on and on"):
        await sites.public().get(LINK, most=100)
    sites.has(LINK, status=302, location="http://school.example/cal.ics")
    with pytest.raises(Refused, match="encrypted"):
        await sites.public().get(LINK, most=100)


async def test_too_big_compressed_and_errors() -> None:
    sites = FakePublicSites()
    sites.has(LINK, b"x" * 101)
    with pytest.raises(TooBig):
        await sites.public().get(LINK, most=100)
    sites.has(LINK, b"x", headers={"content-encoding": "gzip"})
    with pytest.raises(Refused, match="compressed"):
        await sites.public().get(LINK, most=100)
    sites.has(LINK, status=404)
    with pytest.raises(Answered) as told:
        await sites.public().get(LINK, most=100)
    assert told.value.status == 404


@pytest.mark.parametrize("url", ["ftp://a.example/x", "file:///etc/passwd", "https://", "x"])
async def test_what_isnt_a_web_address(url: str) -> None:
    with pytest.raises(Refused):
        await FakePublicSites().public().get(url, most=100)


async def test_no_error_says_the_link() -> None:
    sites = FakePublicSites()
    sites.down = True
    with pytest.raises(httpx.HTTPError) as told:
        await sites.public().get(LINK, most=100)
    assert "secret" not in str(told.value)
    assert not are_public([]) and are_public([PUBLIC])
