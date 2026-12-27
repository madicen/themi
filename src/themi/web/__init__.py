"""Themi's HTTP side: the health check and the management website."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Literal, Protocol

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from themi import clock
from themi.storage import migrations
from themi.storage.db import Database

if TYPE_CHECKING:
    from themi.web.site import SiteContext

PollerState = Literal["alive", "stalled", "starting", "disabled"]
# A healthy long poll returns at least every poll_timeout seconds; allow slack.
STALL_AFTER = timedelta(minutes=2)


class PollerStatus(Protocol):
    @property
    def last_poll_at(self) -> datetime | None: ...


@dataclass
class HealthSources:
    db: Database
    poller: PollerStatus | None  # None when Telegram is disabled
    started_at: datetime
    unwritten: Callable[[], int] | None = None  # CH2: `Outbox.waiting_for_a_surface`


def poller_state(sources: HealthSources, now: datetime) -> PollerState:
    if sources.poller is None:
        return "disabled"
    last = sources.poller.last_poll_at
    if last is None:
        return "starting" if now - sources.started_at < STALL_AFTER else "stalled"
    return "alive" if now - last < STALL_AFTER else "stalled"


def create_app(sources: HealthSources, site: SiteContext | None = None) -> FastAPI:
    app = FastAPI(title="Themi", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health() -> JSONResponse:
        now = clock.now()
        try:
            sources.db.scalar("SELECT 1")
            db_ok = True
        except Exception:
            db_ok = False
        try:
            current = migrations.current_version(sources.db) if db_ok else -1
            latest = migrations.discover()[-1].version
            schema = "current" if current == latest else "behind"
        except Exception:
            schema = "unknown"
        poller = poller_state(sources, now)
        ok = db_ok and schema == "current" and poller in ("alive", "starting", "disabled")
        body: dict[str, str | int] = {
            "status": "ok" if ok else "degraded",
            "database": "ok" if db_ok else "unreachable",
            "schema": schema,
            "telegram_poller": poller,
        }
        waiting = sources.unwritten() if sources.unwritten is not None and db_ok else 0
        if waiting:  # CH2: for someone on no chat that's on
            body["waiting_for_a_chat"] = waiting
        return JSONResponse(body, status_code=200 if ok else 503)

    if site is not None:
        from themi.web.site import install_site

        install_site(app, site)
    return app


def site_base_url(public_url: str, host: str, port: int) -> str:
    """Where people reach the website: the public URL if set, else the local address.
    On this computer that's `localhost`, not 127.0.0.1: browsers count only localhost as
    secure without HTTPS, and passkeys need a secure site (SP7b)."""
    if public_url:
        return public_url.rstrip("/")
    shown = "localhost" if host in ("0.0.0.0", "", "127.0.0.1", "::1") else host
    return f"http://{shown}:{port}"
