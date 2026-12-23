"""FL4: the flight cards' place on the wall (AR7: brought by the Flights module,
`themi.modules.wall`). Nothing on them is tapped: the countdown is the wall's own."""

from __future__ import annotations

from themi.modules.wall import WallPart
from themi_home.flight_wall import FlightWall


def wall_part(flight_wall: FlightWall) -> WallPart:
    """At the top of Together, and on the phone's Together page."""
    return WallPart(
        "flights",
        order=20,
        template="wall/_flight.html",
        card=lambda asked: flight_wall.cards(),
        on_phone=True,
    )
