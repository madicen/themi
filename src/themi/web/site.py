"""The management website: sign-in, the dashboard and personal settings.

The admin, trust-tier, rules-and-memory and AI pages live in sibling modules
and are installed from `install_site`.

Server-rendered HTML with a little HTMX (vendored, no CDN). Every page works
without JavaScript; HTMX just swaps a card in place instead of reloading.

Security:
- Sign-in by one-time link from the bot, or with Google for members' addresses
  (the google module's pages).
- Sessions are server-side; the cookie is HttpOnly and SameSite=Lax, and
  Secure when the site is on HTTPS.
- Every POST needs the session's CSRF token (form field or X-CSRF-Token header).
- Pages only ever show or change the signed-in member's own personal
  settings: no such page takes a member id.
- A strict Content-Security-Policy allows only same-origin scripts and styles.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import replace
from datetime import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from themi.accounts import BusyTime, InvalidValue, Member
from themi.accounts.household import HouseholdSettings
from themi.accounts.models import DAY_NAMES
from themi.accounts.passkeys import Passkeys
from themi.accounts.preferences import Preferences
from themi.accounts.setting import PageHeading
from themi.accounts.spoken import PRONOUNS
from themi.accounts.store import MENU_BAR_MAX
from themi.autonomy import Decision
from themi.config import load_template, template_packages
from themi.core import keys, pronouns
from themi.modules import StartReport, icons
from themi.modules.groups import ADMIN_PAGES, AI, FAMILY_PAGES, OTHER, OWN_TINT, SETUP_PAGES
from themi.modules.web import MenuEntry
from themi.web import welcome
from themi.web.auth import COOKIE_NAME, VISIT
from themi.web.core_rows import CORE_ROWS
from themi.web.home_page import home_values
from themi.web.kit import (
    HERE,
    SESSION_HEADER,
    AdminsOnly,
    Kit,
    NotInAVisit,
    NotSignedIn,
    SiteContext,
    static_file,
)
from themi.web.setting_rows import SettingsPage, linked_rows, offered
from themi.web.welcome import SITE_LINK_CHANNELS

__all__ = ["SiteContext", "install_site"]

log = logging.getLogger(__name__)

TRACKING_LABELS = {
    "text_notes": 'Notes about how you\'re doing ("that call took a lot out of me")',
    "message_timing": "When you tend to reply, and how quickly",
    "device_activity": "Activity from household devices (laundry, feeders, a display's routines)",
    "calendar": "When your Google calendar says you're busy (never what the events are)",
    "reactions": "How you react to Themi's messages (👍 or 👎), to learn what lands",
}
EVENT_WORDS = {
    "staged": "Asked about",
    "auto_approved": "Handled automatically",
    "approved": "Approved",
    "executed": "Done",
    "execution_failed": "Didn't go through",
    "declined": "Left as is",
    "snoozed": "Put off",
    "resurfaced": "Asked again",
    "expired": "Lapsed",
}
STRENGTH_LABELS = {
    0: "Light: only soften outright demands",
    1: "Gentle: also soften reminders and pressure",
    2: "Standard: also soften instructions",
    3: "Strict: soften anything that sounds like a must",
}
EXPIRED_INVITE = "That invite doesn't work any more"
NEW_INVITE = "Invites work once, for 24 hours. An admin can make a new one."
EXPIRED_LINK = "Sign-in links work once, for 10 minutes."


# RC1a: the cookbook page runs Google's file picker, the one page that loads Google's own
# scripts (agreed 2026-11-06). Only a page that asks for it (the X-Themi-Page header) gets it.
PICKER_POLICY = (
    "default-src 'self'; "
    "script-src 'self' https://apis.google.com https://accounts.google.com https://*.gstatic.com; "
    "style-src 'self' 'unsafe-inline' https://accounts.google.com https://*.gstatic.com; "
    "img-src 'self' data: https://*.gstatic.com https://*.googleusercontent.com; "
    "frame-src https://docs.google.com https://drive.google.com https://accounts.google.com "
    "https://content.googleapis.com; "
    "connect-src 'self' https://*.googleapis.com https://accounts.google.com; "
)


# The chat channels where /site (Slack: `/themi site`) sends a sign-in link (SL5): in
# welcome.py, which its steps need too.


def sign_in_hint(channels: set[str]) -> str:
    """How to get a sign-in link, in the words of the chats this Themi has (SL5)."""
    ways = []
    if "telegram" in channels:
        ways.append("/site to Themi in Telegram")
    if "slack" in channels:
        ways.append("/themi site in Slack")
    if "discord" in channels:
        ways.append("/site to Themi in Discord")
    if not ways:
        return "Sign in with a passkey or Google, or ask an admin for a link."
    return f"Sending {' or '.join(ways)} gets you a sign-in link."


def signed_out_page(request: Request, kit: Kit, problem: str = "") -> Response:
    """The ways in. `problem`: what was wrong with a link pasted there (AP8a)."""
    app = kit.app
    return kit.page(
        request,
        "message.html",
        400 if problem else 200,
        title="You're signed out",
        body=sign_in_hint(set(app.channel.channels)),
        offer_google=True,
        offer_passkey=Passkeys(app.store).any(),  # SP7b
        offer_code=Passkeys(app.store).any_recovery_code(),  # TP9
        offer_paste=True,
        problem=problem,
    )


def security_headers(response: Response, form_targets: str = "", *, private: bool = False) -> None:
    """`form_targets`: extra origins a form may lead to (Google's sign-in page, via redirect).
    `private` (TP3): no page loads anything from outside, or is framed by Telegram's."""
    form_action = f"'self' {form_targets}".strip()
    page = response.headers.get("X-Themi-Page")
    if page is not None:
        del response.headers["X-Themi-Page"]
    base = (
        PICKER_POLICY
        if page == "picker" and not private
        else "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    )
    if page == "session":
        # BD4b, bug 2026-11-07: the session page loads its step pictures with its session
        # header (Telegram's browser may drop cookies) and shows them from blob: addresses,
        # made by its own script from its own server's answers.
        base = base.replace("img-src 'self' data:;", "img-src 'self' data: blob:;")
    # BD3a: the session page opens as a Telegram Mini App, which Telegram's web app frames.
    ancestors = "https://web.telegram.org" if page == "session" and not private else "'none'"
    response.headers["Content-Security-Policy"] = (
        f"{base}frame-ancestors {ancestors}; form-action {form_action}; base-uri 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    if page != "session":
        response.headers["X-Frame-Options"] = "DENY"
    # Login links carry their token in the URL; never leak it in a Referer.
    response.headers["Referrer-Policy"] = "no-referrer"


# WA5: types a slim container's MIME table may not know. Without them the wall's trills and
# the body double's loops went out as application/octet-stream, which the frame won't play.
MEDIA_TYPES = {".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".wav": "audio/wav"}


class PackStatic(StaticFiles):
    """CR17b: the core's static files under /static/, and each pack's under
    /static/<pack>/ (one mount, so the routes stay as they were)."""

    def __init__(self, core: Path, packs: dict[str, Path]) -> None:
        super().__init__(directory=str(core))
        self.packs = packs

    def file_response(
        self,
        full_path: str | os.PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        media = MEDIA_TYPES.get(Path(full_path).suffix.lower())
        if media is not None and response.status_code != 304:
            response.headers["content-type"] = media
        return response

    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        head, _, rest = path.partition("/")
        folder = self.packs.get(head) if rest else None
        if folder is None:
            return super().lookup_path(path)
        try:
            full = static_file(path, self.packs)
            return str(full), os.stat(full)
        except (ValueError, FileNotFoundError, NotADirectoryError):
            return "", None


def install_site(web: FastAPI, ctx: SiteContext) -> None:
    from themi.web import (
        accounts_page,
        admin_pages,
        ai_pages,
        claim_pages,
        dev_pages,
        modules_page,
        passkey_pages,
        people_pages,
        phone_pages,
        private_page,
        template_pages,
        usage_pages,
        visits,
    )

    kit = Kit(ctx)
    modules_pages = ctx.app.services.web_pages
    services = ctx.app.services
    names = words(services.start_report.template if services.start_report else "family")
    kit.templates.env.globals["words"] = names
    menu = Menu(
        [
            *core_menu(services, names),
            *(entry for pages in modules_pages for entry in pages.menu),
        ],
        names,
    )
    kit.templates.env.globals["menu_bar"] = menu.bar
    kit.templates.env.globals["menu_has"] = lambda href: href in menu.by_href  # F66f
    kit.templates.env.globals["new_tab"] = menu.new_tab  # F66f
    kit.templates.env.globals["menu_icon"] = menu.icon  # ST3
    kit.templates.env.globals["menu_tint"] = menu.tint  # MP9
    kit.templates.env.globals["household_part"] = lambda member, module, *names: (
        SettingsPage(ctx.app, HouseholdSettings, member).part(module, names)
        if member.is_admin
        else None
    )  # ST4
    kit.templates.env.globals["page_settings"] = PageSettings(ctx.app, menu)  # ST4
    # F35a: Themi in the third person, as the family chose ("on her own", "she's back").
    kit.templates.env.globals["themi_words"] = lambda: pronouns.pronouns(
        pronouns.chosen(ctx.app.store)
    )
    google = ctx.app.services.maybe(keys.google)
    private = ctx.app.services.start_report.private  # TP3
    # Linking POSTs to Themi, which redirects to Google; browsers check that redirect too.
    form_targets = _origin(google.oauth.config.auth_url) if google is not None else ""
    home_connect = ctx.app.services.maybe(keys.home_connect)
    if home_connect is not None:  # and to Home Connect's and SingleKey ID's, to link it (H1)
        config = home_connect.client.config
        hops = f"{_origin(config.base_url)} {_origin(config.sign_in_url)}"
        form_targets = f"{form_targets} {hops}".strip()
    music = ctx.app.services.maybe(keys.music)
    if music is not None:  # BD5b: linking Spotify leads to its sign-in page
        accounts = _origin(music.links.client.config.accounts_url)
        form_targets = f"{form_targets} {accounts}".strip()
    web.mount("/static", PackStatic(HERE / "static", kit.static_folders), name="static")

    def visit_refusal(request: Request) -> Response | None:
        """AP4: the answer for a page a visit doesn't open; None for any other request."""
        token = request.headers.get(SESSION_HEADER) or request.cookies.get(COOKIE_NAME) or ""
        if not token.startswith(VISIT):
            return None
        session = kit.auth.session(token)
        if session is None or session.visit is None:
            return None
        more = ctx.app.services.not_in_visits
        visit = session.visit
        if not visits.refused(request.url.path, visit.only, more, visit.back):
            return None
        request.state.session = session
        return own_phone(request)

    def own_phone(request: Request) -> Response:
        return kit.page(
            request,
            "message.html",
            403,
            title="Open this on your own phone",
            body="It isn't for a screen other people can see and touch.",
        )

    @web.exception_handler(NotInAVisit)
    async def not_in_a_visit(request: Request, exc: NotInAVisit) -> Response:
        return own_phone(request)

    @web.middleware("http")
    async def headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = visit_refusal(request) or await call_next(request)
        security_headers(response, form_targets, private=private)
        if request.url.path.startswith("/static/"):  # checked each time (a cheap 304)
            response.headers["Cache-Control"] = "no-cache"
        return response

    @web.exception_handler(NotSignedIn)
    async def not_signed_in(request: Request, exc: NotSignedIn) -> Response:
        # AP4: a visit that's over leads back to its screen's own page
        to = kit.auth.visit_back(request.cookies.get(COOKIE_NAME)) or "/signed-out"
        if request.headers.get("HX-Request"):
            return Response(status_code=401, headers={"HX-Redirect": to})
        return RedirectResponse(to, status_code=303)

    @web.exception_handler(AdminsOnly)
    async def admins_only(request: Request, exc: AdminsOnly) -> Response:
        return kit.page(
            request,
            "message.html",
            403,
            title="Admins only",
            body="This page changes things for the whole household, so it's for admins.",
        )

    @web.exception_handler(PermissionError)
    async def forbidden(request: Request, exc: PermissionError) -> Response:
        log.info("Refused %s %s: %s", request.method, request.url.path, exc)
        return kit.page(
            request,
            "message.html",
            403,
            title="That didn't go through",
            body="The page was out of date. Going back and trying again usually helps.",
        )

    web.include_router(core_routes(kit, menu))
    web.include_router(visits.routes(kit))  # AP4
    web.include_router(phone_pages.routes(kit))  # AP8a
    web.include_router(admin_pages.routes(kit))
    web.include_router(accounts_page.routes(kit))  # CR17a: made of the modules' sections
    web.include_router(people_pages.routes(kit))  # HH3
    web.include_router(ai_pages.routes(kit))
    web.include_router(dev_pages.routes(kit))
    web.include_router(private_page.routes(kit))  # TP4: before /modules/{name}
    web.include_router(template_pages.routes(kit))  # TP5
    web.include_router(modules_page.routes(kit))  # SP4
    web.include_router(usage_pages.routes(kit))  # UC5
    web.include_router(claim_pages.routes(kit))  # SP7a
    web.include_router(passkey_pages.routes(kit))  # SP7b
    for pages in modules_pages:  # CR4: each loaded module's pages
        web.include_router(pages.routes(kit))


def core_routes(kit: Kit, menu: Menu) -> APIRouter:
    router = APIRouter()
    app = kit.app

    # ----- signing in and out -------------------------------------------------

    @router.get("/login/{token}", response_class=HTMLResponse)
    def login_page(request: Request, token: str) -> HTMLResponse:
        if not kit.auth.link_is_valid(token):
            return kit.page(
                request,
                "message.html",
                410,
                title="That link has expired",
                body=f"{EXPIRED_LINK} {sign_in_hint(set(app.channel.channels))}",
                offer_google=True,
            )
        return kit.page(request, "login.html", action=f"/login/{token}")

    @router.post("/login/{token}")
    def login(request: Request, token: str) -> Response:
        member = kit.auth.consume_link(token)
        if member is None:
            return kit.page(
                request,
                "message.html",
                410,
                title="That link has expired",
                body=f"{EXPIRED_LINK} {sign_in_hint(set(app.channel.channels))}",
            )
        return kit.signed_in(member)

    # CH7: an invite works on the website too, so a household needs no Telegram. Like a
    # sign-in link, opening it uses nothing up: only Continue does.
    @router.get("/join/{code}", response_class=HTMLResponse)
    def join_page(request: Request, code: str) -> HTMLResponse:
        if not app.store.invite_works(code):
            return kit.page(request, "message.html", 410, title=EXPIRED_INVITE, body=NEW_INVITE)
        return kit.page(request, "login.html", action=f"/join/{code}")

    @router.post("/join/{code}")
    def join(request: Request, code: str) -> Response:
        member = app.store.join_by_invite(code)
        if member is None:
            return kit.page(request, "message.html", 410, title=EXPIRED_INVITE, body=NEW_INVITE)
        return kit.signed_in(member, "/chat" if "web_chat" in app.channel.channels else "/")

    @router.get("/signed-out", response_class=HTMLResponse)
    def signed_out(request: Request) -> Response:
        if app.store.get_family() is None:  # SP7a: nobody has claimed this Themi yet
            return RedirectResponse("/claim", status_code=303)
        return signed_out_page(request, kit)

    @router.post("/logout")
    async def logout(request: Request) -> Response:
        await kit.checked(request)
        cookie = request.cookies.get(COOKIE_NAME)
        for listener in app.services.sign_out_listeners:  # AP8b
            listener(cookie or "")
        kit.auth.end_session(cookie)
        response = RedirectResponse("/signed-out", status_code=303)
        response.delete_cookie(COOKIE_NAME)
        return response

    # ----- dashboard ------------------------------------------------------------

    def dashboard_values(member: Member) -> dict[str, Any]:
        autonomy = app.services.autonomy
        actions = autonomy.open_for(member)
        # CR17a: a module's line stands for some of these (F16b: the noise digest's emails
        # are one link to their own page, not a card each).
        waiting = [link for fn in app.services.waiting_links if (link := fn(member))]
        held = {i for link in waiting for i in link.held}
        actions = [a for a in actions if a.id not in held]
        activity = app.db.query(
            "SELECT a.event, a.created_at, p.summary FROM action_audit a "
            "JOIN pending_actions p ON p.id = a.action_id "
            "WHERE p.member_id = ? AND a.event IN "
            "('auto_approved', 'executed', 'execution_failed', 'declined', 'snoozed', 'expired') "
            "ORDER BY a.id DESC LIMIT 12",
            (member.id,),
        )
        alerts = []
        report = app.services.start_report
        broken = [f"{s.name} couldn't start: {s.reason}" for s in report.failed()]
        setup_steps = (
            finish_setting_up(report, set(app.channel.channels)) if member.is_admin else []
        )
        if (
            member.is_admin
            and not set(member.channels) & SITE_LINK_CHANNELS
            and not Passkeys(app.store).of(member)
        ):  # SP7b: no /site link for them, so a passkey is their way back in
            setup_steps.append(("Add a passkey, so you can sign in again later.", "/passkeys"))
        if member.is_admin:
            # SP1: a module that couldn't start, said to admins (SP7a: the rest of what
            # SP1 said is on the "Finish setting up" card)
            alerts.extend(broken)
            for category in autonomy.categories():
                if category.escalated:
                    alerts.append(
                        f"{category.label} is asking again because: {category.escalation_reason}"
                    )
        failed = [a for a in actions if a.status == "failed"]
        if failed:
            alerts.append(f"{len(failed)} action(s) didn't go through and can be tried again.")
        panels: list[str] = []  # CR17a: the modules' panels, in their order
        left: list[str] = []  # WS2: Home's left column (what needs you)
        values: dict[str, Any] = {}
        for panel in sorted(app.services.dashboard_panels, key=lambda p: p.order):
            (left if panel.side == "left" else panels).append(panel.template)
            values.update((panel.values(member) or {}) if panel.values else {})
        return {
            **values,
            **home_values(app.services, list(app.modules), member, actions, waiting),
            "panels": panels,
            "left_panels": left,
            "actions": actions,
            "waiting": waiting,
            "activity": [
                {**row, "words": EVENT_WORDS.get(row["event"], row["event"])} for row in activity
            ],
            "alerts": alerts,
            "modules_link": bool(member.is_admin and broken),  # SP4: links to Modules
            "setup_steps": setup_steps,  # SP7a
        }

    @router.get("/", response_class=HTMLResponse)
    def dashboard(request: Request) -> HTMLResponse:
        session = kit.current(request)
        steps = welcome.steps(app, session.member, kit.templates.env.globals["words"])
        if welcome.shown(app, session.member, steps):  # a new Themi: setting it up
            return kit.with_flash(
                request,
                "welcome.html",
                session,
                steps=steps,
                ready=welcome.ready(steps),
            )
        return kit.with_flash(
            request, "dashboard.html", session, **dashboard_values(session.member)
        )

    @router.post("/welcome/done")
    async def welcome_done(request: Request) -> Response:
        await kit.checked(request, admin=True)
        welcome.dismiss(app)
        return kit.redirect("/", "The rest of setting up is on Home, and on Modules.")

    @router.post("/actions/{action_id:int}/{decision}")
    async def decide(request: Request, action_id: int, decision: str) -> Response:
        session, _ = await kit.checked(request)
        try:
            choice = Decision(decision)
        except ValueError:
            return kit.page(request, "message.html", 404, title="Not found", body="")
        message = await app.approvals.resolve(action_id, choice, session.member)
        if request.headers.get("HX-Request"):
            action = app.services.autonomy.action(action_id)
            return kit.page(
                request, "_action_card.html", action=action, result=message, csrf=session.csrf_token
            )
        return kit.redirect("/", message)

    @router.get("/more", response_class=HTMLResponse)
    def more(request: Request, opened: str = Query("", alias="open")) -> HTMLResponse:
        session = kit.current(request)
        member = session.member
        pages = menu.pinnable(member)
        on_bar = menu.bar_pages(member)
        groups = menu.more_groups(member)
        off_bar = [(h, label, hint) for h, label, hint in menu.main_pages() if h not in on_bar]
        if off_bar:  # Home, Tasks or Lists taken off the bar: still a tap away
            groups.insert(0, (OFF_BAR, off_bar))
        return kit.with_flash(
            request,
            "more.html",
            session,
            groups=groups,
            bar=[(href, pages[href]) for href in on_bar],
            bar_full=len(on_bar) >= MENU_BAR_MAX,
            # what could go on the bar, under the page's own headings
            to_pin=[
                (title, [(h, pages[h]) for h, _, _ in links if h in pages and h not in on_bar])
                for title, links in groups
            ],
            bar_open=opened == "bar",
        )

    @router.post("/more/bar")
    async def change_bar(request: Request) -> Response:
        """Pin, unpin or move a page on the signed-in member's own menu bar (F28c), and back
        to it, still open."""
        session, form = await kit.checked(request)
        member = session.member
        action, href = str(form.get("action", "")), str(form.get("href", ""))
        bar = menu.bar_pages(member)
        if action == "reset":
            app.store.set_menu_bar(member, member.id, None)
            return kit.redirect(BAR, "The bar is back to Home, Tasks and Lists.")
        if action == "pin" and href not in menu.pinnable(member):
            return kit.page(request, "message.html", 400, title="Not a page", body=NOT_A_PAGE)
        if action not in ("pin", "unpin", "up", "down") or (action != "pin" and href not in bar):
            return kit.redirect(BAR)
        if action == "pin":
            if href in bar:
                return kit.redirect(BAR)
            if len(bar) >= MENU_BAR_MAX:
                return kit.redirect(BAR, BAR_FULL_TEXT)
            bar.append(href)
        elif action == "unpin":
            bar.remove(href)
        else:
            at = bar.index(href)
            to = at - 1 if action == "up" else at + 1
            if 0 <= to < len(bar):
                bar[at], bar[to] = bar[to], bar[at]
        app.store.set_menu_bar(member, member.id, bar)
        return kit.redirect(BAR)

    # ----- personal settings ------------------------------------------------------

    def settings_values(
        member: Member,
        opened: str = "",
        typed: dict[str, Any] | None = None,
        error: str = "",
    ) -> dict[str, Any]:
        """ST1: what the Settings page's Mine tab shows: the core's rows and every loaded
        module's. `typed`: a form that wasn't saved, kept on the page with `error`."""
        values: dict[str, Any] = {
            "day_names": DAY_NAMES,
            "member": member,
            "tracking": [  # EM3: and the switches the installed modules declared
                (
                    name,
                    TRACKING_LABELS.get(name) or app.store.inputs[name].words,
                    member.tracks(name),
                )
                for name in app.store.tracking_inputs()
            ],
            "strengths": STRENGTH_LABELS,
            "pronoun_choices": pronouns.CHOICES,  # F35a
            "themi_pronouns": pronouns.chosen(app.store),
            "person_pronouns": PRONOUNS,  # F87
            "surfaces": surface_choices(app, member),  # CH2
        }
        page = SettingsPage(app, Preferences, member, CORE_ROWS)
        groups = page.groups(values, opened, typed)
        return {**values, "tab": "mine", "groups": groups, "shown": page.shown(), "error": error}

    @router.get("/settings", response_class=HTMLResponse)
    def settings_page(request: Request, opened: str = Query("", alias="open")) -> HTMLResponse:
        session = kit.current(request)
        values = settings_values(session.member, opened)
        del values["member"]  # with_flash gives it
        return kit.with_flash(request, "settings.html", session, **values)

    @router.post("/settings")
    async def save_settings(request: Request) -> Response:
        session, form = await kit.checked(request)
        member = session.member  # always the signed-in member; any member_id field is ignored
        was_off = {n for n in app.store.tracking_inputs() if not member.tracks(n)}
        try:
            with app.store.db.transaction():  # ST1: all of it, or none
                SettingsPage(app, Preferences, member, CORE_ROWS).save(form)
                app.store.update_settings(
                    member,
                    member.id,
                    quiet_start=str(form.get("quiet_start", "")) or None,
                    quiet_end=str(form.get("quiet_end", "")) or None,
                    daily_limit=as_int(form.get("daily_limit")),
                    pda_enabled=form.get("pda_enabled") == "on",
                    pda_strength=as_int(form.get("pda_strength")),
                    phrasing=str(form.get("phrasing", "")) or None,
                    phrasing_notes=str(form.get("phrasing_notes", "")),
                    listen_first=form.get("listen_first") == "on",
                    day_ends=as_int(form.get("day_ends")),
                    pronouns=str(form.get("pronouns", "")) or None,
                    first_surface=(str(form["first_surface"]) if "first_surface" in form else None),
                    tracking={
                        name: form.get(f"track_{name}") == "on"
                        for name in app.store.tracking_inputs()
                    },
                )
        except InvalidValue as exc:
            return kit.page(
                request,
                "settings.html",
                400,
                csrf=session.csrf_token,
                **settings_values(member, typed=form, error=str(exc)),
            )
        choice = str(form.get("themi_pronouns", ""))
        if choice in pronouns.CHOICES:  # F35a: anyone in the family may change it
            app.store.set_household_value(pronouns.PronounSettings.module, "themi_pronouns", choice)
        now_on = [n for n in sorted(was_off) if form.get(f"track_{n}") == "on"]
        if now_on:  # EM9: turned on, it says once what it reads
            words = "; ".join(
                (TRACKING_LABELS.get(n) or app.store.inputs[n].words).lower() for n in now_on
            )
            return kit.redirect(
                "/settings", f"Saved. Now noticing: {words}. Nothing it notices is ever shown."
            )
        return kit.redirect("/settings", "Saved.")

    # ----- ST1: the household's settings, for admins ----------------------------------------

    def household_values(
        member: Member, opened: str = "", typed: dict[str, Any] | None = None, error: str = ""
    ) -> dict[str, Any]:
        page = SettingsPage(app, HouseholdSettings, member)
        groups = page.groups({}, opened, typed)
        return {"tab": "household", "groups": groups, "shown": page.shown(), "error": error}

    @router.get("/settings/household", response_class=HTMLResponse)
    def household_page(request: Request, opened: str = Query("", alias="open")) -> HTMLResponse:
        session = kit.admin(request)
        values = household_values(session.member, opened)
        return kit.with_flash(request, "settings.html", session, **values)

    @router.post("/settings/household")
    async def save_household(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        try:
            with app.store.db.transaction():
                SettingsPage(app, HouseholdSettings, session.member).save(form)
        except InvalidValue as exc:
            return kit.page(
                request,
                "settings.html",
                400,
                member=session.member,
                csrf=session.csrf_token,
                **household_values(session.member, typed=form, error=str(exc)),
            )
        return kit.redirect(menu.back_to(form.get("back")) or "/settings/household", "Saved.")

    @router.post("/settings/busy")
    async def add_busy_time(request: Request) -> Response:
        session, form = await kit.checked(request)
        member = app.store.get_member(session.member.id)
        try:
            busy = BusyTime(
                tuple(d for d in range(7) if form.get(f"day_{d}") == "on"),
                _parse_time(str(form.get("start", ""))),
                _parse_time(str(form.get("end", ""))),
            )
            app.store.update_settings(member, member.id, busy_times=[*member.busy_times, busy])
        except InvalidValue as exc:
            return kit.page(
                request,
                "settings.html",
                400,
                csrf=session.csrf_token,
                **settings_values(member, "busy", error=str(exc)),
            )
        return kit.redirect("/settings?open=busy#busy", f"Busy time added: {busy.label()}.")

    @router.post("/settings/busy/{index:int}/remove")
    async def remove_busy_time(request: Request, index: int) -> Response:
        session, _ = await kit.checked(request)
        member = app.store.get_member(session.member.id)
        if 0 <= index < len(member.busy_times):
            kept = [b for i, b in enumerate(member.busy_times) if i != index]
            app.store.update_settings(member, member.id, busy_times=kept)
        return kit.redirect("/settings?open=busy#busy", "Busy time removed.")

    return router


def finish_setting_up(report: StartReport, chats: Collection[str]) -> list[tuple[str, str]]:
    """SP7a: what's left before this Themi is useful, for an admin's dashboard: (what to do,
    where). Empty once it's done. `chats`: the surfaces this Themi has now, any of which is
    enough (CH7)."""
    steps = []
    if not report.has_ai():
        choices = ", ".join(report.ai_choices) or "an AI provider module"
        steps.append(
            (
                f"Themi has no AI provider yet, so it can't answer. Add one of {choices}.",
                "/modules/gemini",
            )
        )
    if not chats and "slack" in report.modules and "telegram" not in report.modules:
        steps.append(("Set up Slack, so you can chat with Themi there.", "/modules/slack"))
    elif not chats:
        steps.append(
            ("Set up a way to chat with Themi: the website's chat, or Telegram.", "/modules")
        )
    for status in report.modules.values():
        if status.state != "not_set_up" or status.kind == "channel":
            continue
        if status.warn or status.reason.startswith("added"):
            steps.append((f"{status.name} needs its settings.", f"/modules/{status.name}"))
    return steps


CORE_MENU = (
    MenuEntry("/", "Home", "Today, and what's waiting on you", 10, icons.HOME, main=True),
    MenuEntry(
        "/settings",
        "My settings",
        "Quiet hours, messages, phrasing",
        10,
        icons.SETTINGS,
        bar_label="Settings",
        heading=SETUP_PAGES,
    ),
    MenuEntry(  # HH3
        "/people",
        "Your people",
        "Your partners, and who Themi may tell",
        15,
        icons.CHILDREN,
        heading=SETUP_PAGES,
    ),
    MenuEntry(  # AP8a
        "/phone",
        "Themi on your phone",
        "Add it to your Home Screen",
        17,
        icons.PHONE,
        heading=SETUP_PAGES,
    ),
    MenuEntry(
        "/ai",
        "My AI",
        "Which AI does each job",
        20,
        icons.AI,
        bar_label="AI",
        heading=SETUP_PAGES,
        group=AI,
    ),
    MenuEntry(
        "/accounts",
        "Google accounts",
        "Gmail, calendars and Google Tasks",
        30,
        icons.ACCOUNTS,
        bar_label="Accounts",
        heading=SETUP_PAGES,
    ),
    MenuEntry(
        "/accounts#household",
        "Household connections",
        "Appliances, vacuum, calendar",
        40,
        icons.CONNECTIONS,
        admin_only=True,
        heading=SETUP_PAGES,
    ),
    MenuEntry(
        "/tiers",
        "What Themi does alone",
        "What asks first and what's automatic",
        50,
        icons.TIERS,
        bar_label="Tiers",
        heading=SETUP_PAGES,
    ),
    MenuEntry(
        "/family",
        "Family",
        "The household and its people",
        60,
        icons.FAMILY,
        admin_only=True,
        bar_label="Family",
        heading=SETUP_PAGES,
    ),
    MenuEntry(  # SP4: what this Themi is made of, and setting it up
        "/modules",
        "Modules",
        "What Themi can do, and setting it up",
        10,
        icons.MODULES,
        admin_only=True,
        heading=ADMIN_PAGES,
    ),
    MenuEntry(  # UC5
        "/admin/usage",
        "Usage",
        "What Themi used, against the free tiers",
        20,
        icons.USAGE,
        admin_only=True,
        heading=ADMIN_PAGES,
    ),
    MenuEntry(
        "/dev",
        "Development",
        "Update or restart the server",
        50,
        icons.DEV,
        admin_only=True,
        bar_label="Dev",
        heading=ADMIN_PAGES,
    ),
)
# What the core's pages call the people and the place. The family template's words; any
# other Themi (one person at work, or built up from empty) gets plainer ones.
FAMILY_WORDS = {
    "family": "Family",
    "family_hint": "The household and its people",
    "household": "Household",
    "pages": FAMILY_PAGES.title,  # the More page's heading for what's shared
    "name": "Family name",
}
PLAIN_WORDS = {
    "family": "People",
    "family_hint": "Who uses this Themi, and its name",
    "household": "This Themi",
    "pages": "This Themi",
    "name": "Name",
}


HOUSE_WORDS = {  # TP8: people who share a house
    "family": "People",
    "family_hint": "The house and who lives in it",
    "household": "The house",
    "pages": "The house",
    "name": "What the house is called",
}


def words(template: str) -> dict[str, str]:
    """What the pages call its people and the place: what the template says it is (TP5)."""
    kind = load_template(template).words if template in template_packages() else ""
    return {"family": FAMILY_WORDS, "house": HOUSE_WORDS}.get(kind, PLAIN_WORDS)


def core_menu(services: Any, names: dict[str, str]) -> list[MenuEntry]:
    """The core's entries for this Themi: the Accounts ones only when a module puts
    something there (a new Themi has no Google), and the Family page in its words."""
    sections = services.accounts_sections
    shown = {
        "/accounts": any(not s.household for s in sections),
        "/accounts#household": any(s.household for s in sections),
    }
    entries = []
    for entry in CORE_MENU:
        if not shown.get(entry.href, True):
            continue
        if entry.href == "/family":
            entry = replace(
                entry, label=names["family"], hint=names["family_hint"], bar_label=names["family"]
            )
        entries.append(entry)
    return entries


BACK = re.compile(r"(?P<path>/[a-z/]*)(?:\?open=[a-z-]+)?#[a-z-]+")
# An admin's bar on a Themi with no main pages of its own yet (only Home): setting it up.
SETUP_BAR = ("/modules", "/dev")
BAR_FULL_TEXT = "The bar holds four pages, and More. Unpin one first, then pin this one."
BAR = "/more?open=bar#bar"
OFF_BAR = "Taken off your bar"
NOT_A_PAGE = "Only pages from the More page can go on the bar."


def surface_names(app: Any) -> dict[str, str]:
    """CH7: what the family calls each surface this Themi has."""
    titles = {type(m).name: type(m).title for m in app.modules}
    return {
        name: titles.get(name, name.replace("_", " ").capitalize()) for name in app.channel.channels
    }


def surface_choices(app: Any, member: Member) -> list[tuple[str, str]]:
    """CH2: the surfaces Themi can write to them on, the usual first one first."""
    names = surface_names(app)
    usual = app.channel.surfaces(replace(member, first_surface=None))
    return [(name, names[name]) for name in usual]


class PageSettings:
    """ST4: the Settings rows that shape a page, linked at its foot: its own module's, then
    those of the modules its entry names. `page_settings(path, member)` in base.html."""

    def __init__(self, app: Any, menu: Menu) -> None:
        self.app = app
        self.menu = menu

    def entry(self, path: str) -> MenuEntry | None:
        """The page's entry, or that of the page it's under (/recipes for one recipe)."""
        while path.count("/") > 1 and path not in self.menu.by_href:
            path = path.rpartition("/")[0]
        return self.menu.by_href.get(path)

    def __call__(self, path: str, member: Member) -> list[tuple[str, str]]:
        entry = self.entry(path)
        if entry is None or not entry.module:
            return []
        running = {m.name: m for m in self.app.modules}
        links: dict[str, str] = {}
        for name in (entry.module, *entry.settings_of):
            if (module := running.get(name)) is None:
                continue
            cls = type(module)
            if cls.preferences and offered(cls.preferences, self.app.services, member):
                for row, title in linked_rows(cls, cls.preferences, running.values(), CORE_ROWS):
                    links[f"/settings?open={row}#{row}"] = title
            if cls.household and member.is_admin:
                for row, title in linked_rows(cls, cls.household, running.values()):
                    links[f"/settings/household?open={row}#{row}"] = title
        return list(links.items())


class Menu:
    """The More page and the bottom bar (W1, F28c), from the core's entries and the loaded
    modules' (CR4)."""

    def __init__(self, entries: Sequence[MenuEntry], names: dict[str, str] | None = None) -> None:
        self.heading_names = {FAMILY_PAGES: (names or FAMILY_WORDS)["pages"]}
        hrefs = [e.href for e in entries]
        twice = sorted({h for h in hrefs if hrefs.count(h) > 1})
        if twice:
            raise ValueError(f"two menu entries for {', '.join(twice)}")
        self.entries = sorted(entries, key=lambda e: (e.order, e.label))
        self.by_href = {e.href: e for e in entries}

    def back_to(self, said: object) -> str:
        """ST4: the page a form says it was on, when it's one of Themi's (never another
        site's); else empty."""
        found = BACK.fullmatch(str(said or ""))
        return found[0] if found and found["path"] in self.by_href else ""

    def new_tab(self, href: str) -> bool:
        """F66f: a page that opens in a tab of its own (the wall)."""
        entry = self.by_href.get(href)
        return entry is not None and entry.new_tab

    def main_pages(self) -> list[tuple[str, str, str]]:
        """The bar's own pages (Home, Tasks, Lists for the family): the default bar."""
        return [(e.href, e.label, e.hint) for e in self.entries if e.main]

    def default_bar(self, member: Member | None = None) -> tuple[str, ...]:
        """The main pages; for an admin of a Themi with none but Home, Modules and
        Development too (a new Themi, being set up)."""
        main = tuple(href for href, _, _ in self.main_pages())
        if member is not None and member.is_admin and main == ("/",):
            return (*main, *(href for href in SETUP_BAR if href in self.by_href))
        return main

    def more_groups(self, member: Member) -> list[tuple[str, list[tuple[str, str, str]]]]:
        """The More page (W1): every page past the bottom bar's, under its heading (ST3:
        its module's group's, or the one its entry names)."""
        under: dict[PageHeading, list[tuple[str, str, str]]] = {}
        for e in self.entries:
            if e.main or (e.admin_only and not member.is_admin):
                continue
            if e.shown is None or e.shown(member):
                heading = e.heading or OTHER.pages_heading
                under.setdefault(heading, []).append((e.href, e.label, e.hint))
        return [
            (self.heading_names.get(heading, heading.title), under[heading])
            for heading in sorted(under, key=lambda h: (h.order, h.title))
        ]

    def icon(self, href: str) -> str:
        entry = self.by_href.get(href)
        return (entry.icon if entry else "") or icons.OTHER

    def tint(self, href: str) -> str:
        """MP9: the colour behind a page's icon on More: its group's, or Themi's own."""
        entry = self.by_href.get(href)
        return entry.group.tint if entry and entry.group else OWN_TINT

    def pinnable(self, member: Member) -> dict[str, str]:
        """Every page this member can open that can go on the bar: path -> label. A part of
        a page ("/accounts#household") can't; its page can."""
        pages = {href: label for href, label, _ in self.main_pages()}
        for _, links in self.more_groups(member):
            pages.update({href: label for href, label, _ in links if "#" not in href})
        return pages

    def bar_pages(self, member: Member) -> list[str]:
        """The pages on this member's bar, in order: their choice, less any they can no
        longer open (an admin page after the role changed, a module turned off)."""
        pages = self.pinnable(member)
        chosen = self.default_bar(member) if member.menu_bar is None else member.menu_bar
        return [href for href in chosen if href in pages]

    def bar(self, member: Member, path: str) -> list[dict[str, Any]]:
        """The bar for base.html: the member's pages and More, the one for `path` current
        (More for any page not on the bar)."""
        pages = self.pinnable(member)
        items = []
        for href in self.bar_pages(member):
            entry = self.by_href.get(href)
            items.append(
                {
                    "href": href,
                    "label": (entry.bar_label if entry else "") or pages[href],
                    "icon": self.icon(href),
                    "current": _is_on(href, path),
                    "dots": False,
                    "new_tab": self.new_tab(href),
                    "badge": entry.badge(member) if entry and entry.badge else 0,
                }
            )
        on_some = any(item["current"] for item in items)
        items.append(
            {
                "href": "/more",
                "label": "More",
                "icon": icons.MORE,
                "current": not on_some,
                "dots": True,
                "new_tab": False,
                "badge": 0,
            }
        )
        return items


def _is_on(href: str, path: str) -> bool:
    return path == href if href == "/" else path == href or path.startswith(f"{href}/")


def _parse_time(text: str) -> time:
    try:
        hours, minutes = text.split(":")
        return time(int(hours), int(minutes))
    except ValueError as exc:
        raise InvalidValue("a busy time needs a start and an end, like 09:00") from exc


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def as_int(value: Any) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(str(value))
    except ValueError as exc:
        raise InvalidValue(f"{value!r} isn't a whole number") from exc
