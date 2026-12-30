"""AP3: `/app`, where a frame gets the Themi app and its updates. No sign-in: nothing on it is
anyone's, and a frame isn't signed in until it has the app."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from themi.web.phone_pages import open_the_app
from themi_home.wall_app import APK, AppFile, app_file
from themi_home.wall_desk import Desk


def there() -> AppFile:
    found = app_file()
    if found is None:
        raise HTTPException(404)
    return found


def connect_link(address: str) -> str | None:
    """Opens the installed app with this Themi's address filled in. Pressing Connect there is
    still a person's. None without https, which the app needs."""
    secure, _, host = address.rstrip("/").partition("https://")
    return open_the_app(f"connect/{host}") if host and not secure and "/" not in host else None


def routes(desk: Desk) -> APIRouter:
    router = APIRouter()

    @router.get("/app", response_class=HTMLResponse)
    def page(request: Request) -> HTMLResponse:
        address = desk.kit.ctx.base_url
        return desk.kit.page(
            request, "wall/app.html", app=there(), address=address, connect=connect_link(address)
        )

    @router.get("/app/themi.apk")
    def download() -> FileResponse:
        app = there()
        return FileResponse(
            app.path,
            media_type=APK,
            filename=f"themi-{app.version}.apk",
            headers={"Cache-Control": "no-cache"},
        )

    @router.get("/app/latest.json")
    def latest() -> JSONResponse:
        """What the app's own Update asks."""
        return JSONResponse({"version": there().version}, headers={"Cache-Control": "no-store"})

    return router
