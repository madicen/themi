"""AP8a: the website as an app on someone's own phone, with no app store: its manifest, a
service worker, and how to add it to the Home Screen.

An iPhone's Home Screen app doesn't share Safari's sign-in, and a link opens in Safari, never
in it. So the signed-out page takes a pasted link, and `/phone` makes one to copy.

The service worker (`sw.js`) keeps nobody's pages on the phone: it only says when Themi can't
be reached, and shows notifications (AP8b). The wall has a worker of its own."""

from __future__ import annotations

import re

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from themi.web.kit import Kit, asset, static_file

PASTED = re.compile(r"/(login|join)/([A-Za-z0-9_-]{6,100})(?=$|[\s?#/])")
NOT_A_LINK = "That isn't a sign-in link. Copy the whole link, then paste it here."


def pasted_path(text: str) -> str | None:
    """The page a pasted sign-in link or invite opens; None for anything else."""
    found = PASTED.search(text.strip()[:500])
    return f"/{found[1]}/{found[2]}" if found else None


# AP9: the Themi app on someone's own Android phone, as its WebView names itself. (On a wall
# it's `ThemiApp`: `themi_home.wall_devices`.)
IN_THE_APP = re.compile(r"\sThemiPhone/\d{1,3}\.\d{1,3}\.\d{1,3}$")


def in_the_app(request: Request) -> bool:
    return IN_THE_APP.search(request.headers.get("user-agent", "")) is not None


def open_the_app(at: str) -> str:
    """A link that opens the Themi app: `login/…` or `connect/…`. It names the app, so no other
    app that claims `themi:` is given it."""
    return f"intent://{at}#Intent;scheme=themi;package=io.github.madicen.themi;end"


def back_to_the_app(token: str) -> str:
    """A link that opens the app at a sign-in link's page."""
    return open_the_app(f"login/{token}")


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    @router.get("/manifest.webmanifest")
    def manifest() -> JSONResponse:
        """Nothing private: a phone reads it without a sign-in."""

        def icon(size: int, purpose: str) -> dict[str, str]:
            return {
                "src": asset(f"icons/icon-{size}.png", kit.static_folders),
                "sizes": f"{size}x{size}",
                "type": "image/png",
                "purpose": purpose,
            }

        return JSONResponse(
            {
                "name": "Themi",
                "short_name": "Themi",
                "id": "/",
                "start_url": "/",
                "scope": "/",
                "display": "standalone",
                "background_color": "#ffffff",
                "theme_color": "#3d6f6a",
                "icons": [icon(192, "any"), icon(512, "any"), icon(512, "maskable")],
            },
            media_type="application/manifest+json",
        )

    @router.get("/sw.js")
    def service_worker() -> Response:
        return Response(
            static_file("sw.js", kit.static_folders).read_text(),
            media_type="text/javascript",
            headers={"Cache-Control": "no-cache"},
        )

    @router.get("/phone", response_class=HTMLResponse)
    def phone(request: Request) -> Response:
        return kit.with_flash(request, "phone.html", kit.current(request), link="")

    @router.post("/phone/link", response_class=HTMLResponse)
    async def link(request: Request) -> Response:
        """A sign-in link to copy: good once, for ten minutes, as `/site`'s is."""
        session, _ = await kit.checked(request)
        token = kit.auth.create_link_token(session.member)
        address = f"{kit.ctx.base_url.rstrip('/')}/login/{token}"
        response = kit.with_flash(request, "phone.html", session, link=address)
        response.headers["Cache-Control"] = "no-store"
        return response

    @router.post("/signed-out")
    async def pasted(request: Request) -> Response:
        """A sign-in link pasted into the Home Screen app. It leads to the link's own page,
        where Continue signs them in."""
        path = pasted_path(str((await request.form()).get("link", "")))
        if path is None:
            from themi.web.site import signed_out_page

            return signed_out_page(request, kit, NOT_A_LINK)
        return RedirectResponse(path, status_code=303)

    return router
