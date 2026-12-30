"""Shared plumbing for the website's pages: sessions, CSRF, rendering, messages."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from jinja2.runtime import Context
from markupsafe import Markup

from themi import region
from themi.accounts import Member
from themi.accounts.at_home import at_home
from themi.accounts.spoken import spoken_filter
from themi.core import keys
from themi.localtime import time_words, to_local
from themi.web.auth import COOKIE_NAME, SESSION_TTL, VISIT_KEPT, Session, WebAuth

HERE = Path(__file__).parent
FLASH_COOKIE = "themi_flash"
FLASH_MODULE_COOKIE = "themi_flash_module"  # MP7: the module a flash says isn't set up
FLASH_UNDO_COOKIE = "themi_flash_undo"  # WS1: the Undo a flash offers, as its toast


@dataclass(frozen=True)
class Undo:
    """WS1: what a toast's Undo posts: a path on this site and its form's fields."""

    action: str
    fields: dict[str, str]

    def encoded(self) -> str:
        return quote(json.dumps({"action": self.action, "fields": self.fields}))

    @staticmethod
    def decoded(raw: str | None) -> Undo | None:
        """An Undo from its cookie; anything that isn't one of this site's paths is dropped."""
        if not raw:
            return None
        try:
            value = json.loads(unquote(raw))
            action, fields = str(value["action"]), dict(value["fields"])
        except (ValueError, KeyError, TypeError):
            return None
        if not action.startswith("/") or action.startswith("//"):
            return None
        return Undo(action, {str(k): str(v) for k, v in fields.items()})


SESSION_HEADER = "X-Themi-Session"


def static_file(name: str, packs: dict[str, Path] | None = None) -> Path:
    """Where a static file is: the core's (`themi.css`), or a pack's when the name starts
    with the pack's short name (`home/kitchen.js`, CR17b). Only files that ship with Themi."""
    head, _, rest = name.partition("/")
    root = (packs or {}).get(head) if rest else None
    folder, inner = (root, rest) if root is not None else (HERE / "static", name)
    path = (folder / inner).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError(name)
    return path


def asset(name: str, packs: dict[str, Path] | None = None) -> str:
    """A static file's URL with a fingerprint of its contents, so a browser never keeps
    an old copy after an update (Michael's phone kept the pre-W1 stylesheet)."""
    digest = hashlib.sha256(static_file(name, packs).read_bytes()).hexdigest()[:12]
    return f"/static/{name}?v={digest}"


def inline_svg(name: str, packs: dict[str, Path] | None = None) -> Markup:
    """A static SVG put into the page itself, so the stylesheet can colour and move its
    parts (BD3b's chameleon). Only files that ship with Themi."""
    path = static_file(name, packs)
    if path.suffix != ".svg":
        raise ValueError(name)
    return Markup(_read(path))


@cache
def _read(path: Path) -> str:
    return path.read_text()


class NotSignedIn(Exception):
    pass


class AdminsOnly(Exception):
    pass


class NotInAVisit(Exception):
    """AP4: something a visit on a shared screen doesn't open."""


@dataclass
class SiteContext:
    app: Any  # themi.app.App (typed loosely to keep this module import-light)
    base_url: str
    secure_cookies: bool


class Kit:
    def __init__(self, ctx: SiteContext) -> None:
        self.ctx = ctx
        self.app = ctx.app
        self.auth = WebAuth(ctx.app.store)
        # CR17b: the core's templates first, then each loaded pack's; static files from a
        # pack are named with its short name first ("home/kitchen.js").
        self.static_folders: dict[str, Path] = {
            name: folder / "static"
            for name, folder in ctx.app.services.web_folders.items()
            if (folder / "static").is_dir()
        }
        folders = [HERE / "templates"] + [
            folder / "templates"
            for folder in ctx.app.services.web_folders.values()
            if (folder / "templates").is_dir()
        ]
        self.templates = Jinja2Templates(directory=[str(f) for f in folders])
        self.templates.env.filters["local_time"] = self.local_time
        self.templates.env.filters["clock"] = time_words
        self.templates.env.globals["money_sign"] = lambda: region.sign().strip()  # HH12
        # F87: fixed text written with "she", in the child's (or the children's) pronouns
        self.spoken = spoken_filter(ctx.app.store.list_children)
        self.templates.env.filters["spoken"] = self._spoken_now
        self.templates.env.filters["at_home"] = self._at_home_now  # TP6
        self.templates.env.globals["asset"] = lambda name: asset(name, self.static_folders)
        self.templates.env.globals["inline_svg"] = lambda name: inline_svg(
            name, self.static_folders
        )

    @pass_context
    def _spoken_now(self, context: Context, text: str, *who: Any, **either: bool) -> str:
        """Taking the context is what has Jinja ask each time: a filter on fixed words alone
        is worked out once, as the page is compiled, and a later change of pronouns missed."""
        return self.spoken(text, *who, **either)

    @pass_context
    def _at_home_now(self, context: Context, text: str) -> str:
        """Asked each time too, not once as the page is compiled."""
        return at_home(self.app.store, text)

    def timezone(self) -> str:
        family = self.app.store.get_family()
        return family.timezone if family else "UTC"

    def local_time(self, moment: str | datetime | None) -> str:
        if moment is None:
            return ""
        value = datetime.fromisoformat(moment) if isinstance(moment, str) else moment
        local = to_local(value, self.timezone())
        return f"{local:%a} {local.day} {local:%b}, {region.clock(local, minutes=True).upper()}"

    # ----- sessions and CSRF ------------------------------------------------------

    def current(self, request: Request) -> Session:
        # The session page's header (bug 2026-11-07): Telegram's in-app browser may not keep
        # cookies, so the page carries its session itself. A cross-site page can't set it.
        # It comes first: the page's CSRF token is that session's, and an older cookie from a
        # /site sign-in in the same browser must not stand in for it (every tap was refused).
        token = request.headers.get(SESSION_HEADER) or request.cookies.get(COOKIE_NAME)
        session = self.auth.session(token)
        if session is None:
            raise NotSignedIn
        request.state.session = session  # AP4: base.html draws a visit's strip from it
        return session

    def admin(self, request: Request) -> Session:
        session = self.current(request)
        if session.visit is not None:
            raise NotInAVisit
        if not session.member.is_admin:
            raise AdminsOnly
        return session

    async def checked(self, request: Request, *, admin: bool = False) -> tuple[Session, dict]:
        """The session and form for a POST, after checking its CSRF token (and role)."""
        session = self.admin(request) if admin else self.current(request)
        for hold in self.app.services.account_holds:  # MG5: an account that has moved away
            if (reason := hold(session.member, f"web:{request.url.path}")) is not None:
                raise PermissionError(reason)
        form = dict(await request.form())
        submitted = form.get("csrf") or request.headers.get("X-CSRF-Token")
        if not WebAuth.csrf_ok(session, str(submitted) if submitted else None):
            raise PermissionError("missing or wrong CSRF token")
        return session, form

    def signed_in(self, member: Member, to: str = "/") -> RedirectResponse:
        """Start a session for `member` and send them on to `to`."""
        response = RedirectResponse(to, status_code=303)
        response.set_cookie(
            COOKIE_NAME,
            self.auth.start_session(member),
            max_age=int(SESSION_TTL.total_seconds()),
            httponly=True,
            samesite="lax",
            secure=self.ctx.secure_cookies,
        )
        return response

    def visit(self, response: Response, token: str) -> None:
        """AP4: give a shared screen its visit (`WebAuth.start_visit`)."""
        response.set_cookie(
            COOKIE_NAME,
            token,
            max_age=int(VISIT_KEPT.total_seconds()),  # the server ends it; this knows the way back
            httponly=True,
            samesite="lax",
            secure=self.ctx.secure_cookies,
        )

    @property
    def google_signin(self) -> bool:
        return self.app.services.maybe(keys.google) is not None

    # ----- rendering ----------------------------------------------------------------

    def page(self, request: Request, name: str, status: int = 200, **values: Any) -> HTMLResponse:
        values.setdefault("google_signin", self.google_signin)
        response = self.templates.TemplateResponse(request, name, values, status_code=status)
        response.headers["Cache-Control"] = "no-store"
        return response

    def with_flash(
        self, request: Request, name: str, session: Session, **values: Any
    ) -> HTMLResponse:
        """Render a signed-in page, with any one-off message from the previous POST."""
        raw = request.cookies.get(FLASH_COOKIE)
        flash = unquote(raw) if raw else None
        module = request.cookies.get(FLASH_MODULE_COOKIE) if flash else None
        undo = Undo.decoded(request.cookies.get(FLASH_UNDO_COOKIE)) if flash else None
        response = self.page(
            request,
            name,
            flash=flash,
            flash_undo=undo,
            flash_module=module if module and module.isidentifier() else None,
            member=session.member,
            csrf=session.csrf_token,
            **values,
        )
        if flash:
            response.delete_cookie(FLASH_COOKIE)
        if module:
            response.delete_cookie(FLASH_MODULE_COOKIE)
        if request.cookies.get(FLASH_UNDO_COOKIE):
            response.delete_cookie(FLASH_UNDO_COOKIE)
        return response

    def not_set_up(self, url: str, message: str, module: str) -> RedirectResponse:
        """MP7: back to `url` saying `message`; an admin also gets a link to set `module`
        up on the Modules page."""
        response = self.redirect(url, message)
        response.set_cookie(
            FLASH_MODULE_COOKIE,
            module,
            max_age=60,
            httponly=True,
            samesite="lax",
            secure=self.ctx.secure_cookies,
        )
        return response

    def redirect(
        self, url: str, message: str | None = None, undo: Undo | None = None
    ) -> RedirectResponse:
        """Back to `url`, saying `message` once; with `undo`, as a toast with Undo (WS1)."""
        response = RedirectResponse(url, status_code=303)
        if message and undo is not None:
            response.set_cookie(
                FLASH_UNDO_COOKIE,
                undo.encoded(),
                max_age=60,
                httponly=True,
                samesite="lax",
                secure=self.ctx.secure_cookies,
            )
        if message:
            # Quoted: cookies can't carry newlines or most punctuation as-is.
            response.set_cookie(
                FLASH_COOKIE,
                quote(message),
                max_age=60,
                httponly=True,
                samesite="lax",
                secure=self.ctx.secure_cookies,
            )
        return response
