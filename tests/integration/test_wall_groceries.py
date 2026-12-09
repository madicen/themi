"""FD5, FD6: a Safeway order on the wall (the Food deliveries prompts): the note's line on its
delivery day, and (FD6) the groceries card when it's delivered.

Saturday 28 November 2026 in Los Angeles; the wall's bedtime is 11 pm.
"""

from __future__ import annotations

from datetime import datetime

from tests.integration.test_wall_doorstep import (  # noqa: F401  (the fixture)
    local,
    parcels,
    wall,
)
from tests.integration.test_wall_food import the_note
from tests.scenarios.harness import Scenario
from themi import clock
from themi_google.deliveries import Fact, Parcel
from themi_home.wall_view import WallView


def safeway(
    s: Scenario, status: str, at: datetime | None = None, day: int = 28, number: str = "100000001",
) -> Parcel:  # fmt: skip
    found = parcels(s).record(
        s.member("Erin").id,
        Fact(
            shop="Safeway", status=status, at=at or clock.now(), day=local(0, day=day).date(),
            window_start="" if status == "delivered" else "09:00",
            window_end="" if status == "delivered" else "10:00",
            delivered_at=(at or clock.now()) if status == "delivered" else None,
            kind="food", service="Safeway", order_number=number,
        ),
    )  # fmt: skip
    assert found is not None
    return found


# ----- FD5: the note ---------------------------------------------------------------------------


async def test_nothing_the_evening_before(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(22, 4, day=27))
    safeway(wall, "on_the_way")
    assert "Safeway" not in await the_note(wall)


async def test_comes_today_then_on_its_way_then_gone(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(22, 4, day=27))
    safeway(wall, "on_the_way")
    clock.freeze(local(7, 44))
    assert "The Safeway order comes today, 9:00 to 10:00." in await the_note(wall)
    found = WallView(wall.app.services).note()
    assert found is not None and found.why == "Safeway's email says so."
    clock.freeze(local(9, 12))
    safeway(wall, "out_for_delivery")
    assert "The Safeway order is on its way, 9:00 to 10:00." in await the_note(wall)
    clock.freeze(local(9, 45))
    safeway(wall, "delivered", at=local(9, 44))
    assert "Safeway order" not in await the_note(wall)
