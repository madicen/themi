"""AP3: `/app`, where a frame gets the Themi app and its updates. No sign-in: nothing on it is
anyone's, and a frame isn't signed in until it has the app."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from themi_home.wall_app import APK, AppFile, app_file
from themi_home.wall_desk import Desk


def there() -> AppFile:
    found = app_file()
    if found is None:
        raise HTTPException(404)
    return found


def routes(desk: Desk) -> APIRouter:
    router = APIRouter()

    @router.get("/app", response_class=HTMLResponse)
    def page(request: Request) -> HTMLResponse:
        return desk.kit.page(request, "wall/app.html", app=there(), address=desk.kit.ctx.base_url)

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
