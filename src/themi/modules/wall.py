"""What a module puts on the wall (AR7): the wall keeps the frame, the columns, their order
and who may see what; a module brings its own card, its alerts and what a tap on them does.

The wall is itself a module (`themi_home.wall`), and may not be there: a part is added to
`Services.wall_parts` whichever is installed first, and nothing reads them without a wall.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from fastapi import APIRouter, Request
    from fastapi.responses import Response

    from themi.accounts import Member
    from themi.accounts.models import LoggedMessage


class WallDesk(Protocol):
    """What the wall gives the routes a tap on a part goes to. Every one of them asks
    `posted` (or, for a picture, `looking`) first, and answers `gone()` without."""

    def looking(self, request: Request) -> bool:
        """Whether it's a paired frame, or a member signed in on their phone."""
        ...

    async def posted(self, request: Request) -> dict[str, str] | None:
        """A tap's form, its CSRF token checked; None when nobody is looking any more."""
        ...

    def gone(self) -> Response:
        """For a frame that's been signed out: back to pairing."""
        ...

    def member(self, request: Request) -> Member | None:
        """Who's signed in, on a phone; None on a frame."""
        ...

    def draw(self, request: Request, part: str, **asked: Any) -> Response:
        """A part of the screen as it is now: the wall's own ("columns", "night") or a
        module's, by its name. `asked`: what a part's `card` is told, by the part's name (a
        tap that only opens a question)."""
        ...

    def sheet(self, request: Request, template: str, **values: Any) -> Response:
        """SN2: a view of a module's own over the wall (`#wall-view`): its template under
        wall/, what it's given, and `close_after`, the seconds without a touch before it closes
        itself."""
        ...


@dataclass(frozen=True)
class WallLayer:
    """Something over the whole wall (the away screen): `shown` is for its template."""

    shown: Any
    alerts: bool = False  # whether the wall's alerts still come


@dataclass(frozen=True)
class WallCard:
    """A module's part as it is now, for its template."""

    name: str
    template: str
    shown: Any
    at_night: bool = False
    on_phone: bool = False
    under_note: bool = False


@dataclass(frozen=True)
class WallButton:
    """A button among the wall's own at the top, in their style: it opens a view over the wall."""

    label: str
    view: str
    icon: str  # the `d` of a 24 x 24 line drawing


@dataclass(frozen=True)
class WallPart:
    """What one module puts on the wall, under a `name` of its own."""

    name: str
    order: int = 50  # among the other modules' cards, smallest first
    # Its template, under the site's: `card.shown` is what `card` gave (or the layer's
    # `shown`), and `part` says where it is ("columns", "night", or its own name).
    template: str = ""
    # A card at the top of the Together column: what its template shows, () for nothing now.
    # It's given what a tap asked of it (`WallDesk.draw`), or None.
    card: Callable[[Any], Sequence[Any]] | None = None
    at_night: bool = False  # it stays lit on the night screen
    on_phone: bool = False  # it's on the phone's Together page too, polled by itself
    # A strip of its own under Themi's note (the phone's Today tab), polled by itself, and not in
    # Together at all: something to glance at, not to do.
    under_note: bool = False
    # A button at the top, beside Talk to Themi; None while it isn't there. For something opened
    # by a tap, with nothing of its own to show.
    button: Callable[[], WallButton | None] | None = None
    layer: Callable[[datetime], WallLayer | None] | None = None
    routes: Callable[[WallDesk], APIRouter] | None = None
    # NY5: whether the wall's clock is hidden at that moment, with all that shows the time on a
    # frame: the time itself, the now line, how long ago it was updated. Events, alerts, timers
    # and doses keep theirs; the night screen and a grown-up's own phone always show it.
    hides_clock: Callable[[datetime], bool] | None = None
    # AR7b: each is given the wall as it's being drawn (`themi_home.wall_view.WallView`: the
    # time zone, the people's colours, the day's events).
    # Alerts of its own (`themi_home.wall_alerts.WallAlert`), each with its rank.
    alerts: Callable[[Any], Sequence[Any]] | None = None
    # Timers for the kitchen's card, as rows `wall_alerts.kitchen_alerts` reads.
    timers: Callable[[Any], Sequence[dict[str, Any]]] | None = None
    # Columns after the family's (`wall_view.WallColumn`), and whose tick a tap on one is:
    # given the child and the thing's key, None when the tap is dealt with, or isn't hers.
    columns: Callable[[Any], Sequence[Any]] | None = None
    tapped: Callable[[int, str], Member | None] | None = None
    # What else a tap on an alert does, by its key and the answer ("got_it"). The wall keeps
    # the answer itself. A key that isn't this module's is let be.
    answered: Callable[[str, str], None] | None = None
    # Cancel on a timer's card: True when the key is this module's.
    cancel: Callable[[str], Awaitable[bool]] | None = None
    # Who helped with a shared task today, as initials to put on it once it's done; None when
    # there's nobody to (a little one's picture, KL4).
    helped: Callable[[int], tuple[str, ...] | None] | None = None
    # SN3: what the wall's talk sheet leaves out of someone's exchange, by the message's id, and
    # what it says instead ("" for nothing).
    left_out: Callable[[Member, Sequence[LoggedMessage]], Mapping[int, str]] | None = None
