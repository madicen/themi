"""AP4: a visit, a person's own website on a shared screen for a few minutes.

It's a web session of its own kind (`WebAuth.start_visit`), so every page works in it, less
what's here:

- Nothing an admin does. In a visit the session's member has no admin role, so the pages draw
  no admin links or forms, and `Kit.admin` refuses, whoever it is.
- Nothing that signs in, links an account or keeps a key: `REFUSED` below, and what a module
  adds to `services.not_in_visits`.

A visit to one part (`only`, AP6's cook screen) opens nothing else but the screen's own page,
which it can go to and come back from.

The server ends it: only `POST /visit/still`, which the page sends on a real touch, keeps it
going. Asking for one is the screen's business, not the core's (CR21b)."""

from __future__ import annotations

from collections.abc import Iterable

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response

from themi.web.auth import COOKIE_NAME
from themi.web.kit import Kit

# Paths a visit doesn't open, with everything under them.
REFUSED = (
    "/accounts",  # linking, removing and moving accounts
    "/ai",  # AI keys
    "/auth",  # signing in with, and linking, another service
    "/claim",
    "/family",
    "/join",
    "/login",  # a sign-in link would leave the screen signed in for a month
    "/passkeys",
    "/phone",  # AP8a: makes a sign-in link
    "/recovery",
)
# Chat commands that answer with a link to sign in or to link an account.
REFUSED_COMMANDS = ("/site", "/link")


def under(path: str, places: Iterable[str]) -> bool:
    return any(path == place or path.startswith(f"{place}/") for place in places)


def refused(path: str, only: str, more: Iterable[str], back: str = "") -> bool:
    """Whether a visit to `only` (or, with none, to the website) doesn't open `path`. The
    screen's own page, `back`, is everyone's: it's there all along."""
    if under(path, ("/visit", "/static", *((back,) if back else ()))):
        return False
    if only and not under(path, (only,)):
        return True
    return under(path, (*REFUSED, *more))


def refused_command(text: str) -> bool:
    """`/site`, or `/site@themi_bot`, typed in the website's chat."""
    first = text.split(maxsplit=1)[0] if text.strip() else ""
    return first.partition("@")[0].lower() in REFUSED_COMMANDS


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    @router.post("/visit/still")
    async def still(request: Request) -> Response:
        """A touch: the visit goes on. The page sends it at most every 20 seconds."""
        await kit.checked(request)
        kit.auth.keep_visiting(request.cookies.get(COOKIE_NAME))
        return Response(status_code=204)

    @router.post("/visit/done")
    async def done(request: Request) -> Response:
        session, _ = await kit.checked(request)
        kit.auth.end_session(request.cookies.get(COOKIE_NAME))
        back = session.visit.back if session.visit is not None else "/signed-out"
        return RedirectResponse(back, status_code=303)

    return router
