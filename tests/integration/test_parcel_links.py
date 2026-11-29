"""PD1: a parcel keeps its tracking page's link, and a carrier's name replaces "other"."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from tests.fakes.modules import bare_services
from tests.fixtures.family import SeededFamily
from themi import clock
from themi_google.deliveries import Deliveries, Fact

NOW = datetime(2026, 11, 19, 16, 0, tzinfo=UTC)
UNIUNI = "UUS6BJ0000000017209"
LINK = f"https://track.flexport.com/{UNIUNI}"


@pytest.fixture
def parcels(family: SeededFamily) -> Deliveries:
    clock.freeze(NOW)
    return Deliveries(bare_services(family.store))


def test_paypals_other_gives_way_to_the_shops_named_carrier_and_link(
    parcels: Deliveries, family: SeededFamily
) -> None:
    erin = family.erin.id
    parcels.record(
        erin, Fact(shop="Heavys", status="on_the_way", at=NOW, number=UNIUNI, carriers=("other",))
    )
    parcels.record(
        erin,
        Fact(
            shop="Heavys",
            status="on_the_way",
            at=NOW + timedelta(minutes=5),
            number=UNIUNI,
            carriers=("uniuni",),
            link=LINK,
        ),
    )
    [kept] = parcels.parcels()
    assert (kept.carrier, kept.tracking_url) == ("uniuni", LINK)


def test_a_named_carrier_and_a_link_stay_once_set(
    parcels: Deliveries, family: SeededFamily
) -> None:
    erin = family.erin.id
    parcels.record(
        erin,
        Fact(
            shop="Heavys",
            status="on_the_way",
            at=NOW,
            number=UNIUNI,
            carriers=("uniuni",),
            link=LINK,
        ),
    )
    parcels.record(
        erin,
        Fact(
            shop="Heavys",
            status="out_for_delivery",
            at=NOW + timedelta(hours=1),
            number=UNIUNI,
            carriers=("other",),
            link="https://elsewhere.example/track/x",
        ),
    )
    [kept] = parcels.parcels()
    assert (kept.carrier, kept.tracking_url, kept.status) == ("uniuni", LINK, "out_for_delivery")
