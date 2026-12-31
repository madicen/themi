"""The wall's side of a request (AR7): who's looking, a tap's form, and a part of the screen
drawn again. The wall's own routes use it, and so do the ones modules bring
(`themi.modules.wall.WallDesk`)."""

from __future__ import annotations

import contextlib
import hmac
from typing import TYPE_CHECKING, Any

from fastapi import Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import Member
from themi_home.wall_devices import DISPLAY_HEADER, WALL_COOKIE, WallDevice, WallDevices
from themi_home.wall_taps import TAP, WHERE
from themi_home.wall_view import WallItem, WallView
from themi_home.wall_views import WallViews
from themi_home.wall_visits import WallVisits

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi.web.kit import Kit

# The wall's own parts, each refreshed by itself (WA2: and the alerts).
PARTS = ("top", "note", "today", "columns", "week", "smalls", "night", "alerts")


CLOSE_AFTER = 120  # WL5a: seconds without a touch before a view closes itself


def refreshed(response: Response) -> Response:
    """F66e, bug #293: a view's answer that changed a task tells the home screen's columns,
    note and smalls to reload (`wall-refresh`), so closing the view leaves nothing stale."""
    response.headers["HX-Trigger"] = "wall-refresh"
    return response


class Desk:
    def __init__(self, kit: Kit) -> None:
        self.kit = kit
        self.services: Services = kit.app.services
        self.devices: WallDevices = self.services.get(WallDevices)

    # ----- who's looking ------------------------------------------------------

    def frame(self, request: Request) -> WallDevice | None:
        return self.devices.device(
            request.cookies.get(WALL_COOKIE),
            request.headers.get(DISPLAY_HEADER),
            request.headers.get("user-agent"),
        )

    def member(self, request: Request) -> Member | None:
        """Who's signed in, on a phone; None on a frame, also with someone's visit open on it
        (AP4): the wall is everyone's screen all the same."""
        from themi.web.kit import NotSignedIn

        if self.frame(request) is not None:
            return None
        with contextlib.suppress(NotSignedIn):
            return self.kit.current(request).member
        return None

    def viewer(self, request: Request) -> str | None:
        """The CSRF token of whoever is looking (a paired frame, or a member signed in on
        their phone), or None when nobody is."""
        from themi.web.kit import NotSignedIn

        device = self.frame(request)
        if device is not None:
            return device.csrf_token
        try:
            return self.kit.current(request).csrf_token
        except NotSignedIn:
            return None

    def looking(self, request: Request) -> bool:
        return self.viewer(request) is not None

    def gone(self) -> Response:
        """A part asked for by a frame that's been signed out: back to pairing."""
        return Response(status_code=401, headers={"HX-Redirect": "/wall/pair"})

    async def posted(self, request: Request) -> dict[str, str] | None:
        """A POST's form after its CSRF check (the frame's token or a member's session's);
        None when nobody is looking any more."""
        csrf = self.viewer(request)
        if csrf is None:
            return None
        form = {k: str(v) for k, v in (await request.form()).items()}
        submitted = form.get("csrf") or request.headers.get("X-CSRF-Token") or ""
        if not submitted or not hmac.compare_digest(csrf, submitted):
            raise PermissionError("missing or wrong CSRF token")
        return form

    # ----- what's drawn -------------------------------------------------------

    def view(self, request: Request | None = None) -> WallView:
        """Who's looking (`request`) matters to what says the time (NY5): a frame's clock may be
        hidden, a grown-up's own phone's isn't."""
        member = self.member(request) if request is not None else None
        return WallView(self.services, own_phone=member is not None and not member.is_child)

    def has(self, part: str) -> bool:
        return part in PARTS or any(
            p.name == part and (p.on_phone or p.under_note or p.layer is not None)
            for p in self.services.wall_parts
        )

    def draw(self, request: Request, part: str, **asked: Any) -> HTMLResponse:
        screen = self.view(request).screen(asked=asked)
        if part in PARTS:
            more: dict[str, Any] = {"cook_here": self.cook_here(request)} if part == "top" else {}
            return self.kit.page(request, f"wall/_{part}.html", screen=screen, **more)
        card = next(c for c in (*screen.cards, *screen.layers) if c.name == part)
        return self.kit.page(request, card.template, screen=screen, card=card, part=part)

    def cook_here(self, request: Request) -> Member | None:
        """AP6: whose cook screen this frame can go back to."""
        device = self.frame(request)
        visits = self.services.maybe(WallVisits)
        return visits.cook_here(device) if device is not None and visits is not None else None

    def views(self, request: Request | None = None) -> WallViews:
        return WallViews(self.view(request))

    def sheet(self, request: Request, template: str, **values: Any) -> HTMLResponse:
        """One of the views (WL5a), which closes itself after a while without a touch
        (`close_after`, in seconds)."""
        return self.kit.page(request, f"wall/{template}", **{"close_after": CLOSE_AFTER, **values})

    # ----- what's done --------------------------------------------------------

    async def tick(self, by: Member, key: str, item: WallItem) -> None:
        """Something showing ticked, or unticked when it's done, as `by` (WL4)."""
        summary = f"{'Untick' if item.done else 'Tick off'} {item.title} {WHERE}"
        payload = {"key": key, "by": by.id, "done": not item.done}
        await self.services.autonomy.stage(TAP, by, summary, payload, TAP, requested=True)
