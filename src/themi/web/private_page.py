"""TP4: Private, turned on and off (`/modules/private`).

Private keeps everything Themi does in the home (`themi.outside`). Turning it on is a change
like any on the Modules page, put in the draft for the next restart, but this page says first
what goes, what comes, and who it would leave out; and it won't leave Themi unable to answer
or the admin unable to sign in. Turning it off turns nothing else on: what it kept off is
listed, to tick.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import InvalidValue, Member
from themi.accounts.passkeys import Passkeys
from themi.ai.router import server_url
from themi.ai.settings import ResolvedEntry
from themi.modules.groups import group_of, known_groups
from themi.modules.planning import Planner
from themi.modules.portal import Portal
from themi.outside import Home
from themi.web.auth import Session
from themi.web.kit import Kit
from themi.web.modules_page import SIGN_IN_AGAIN, recently_signed_in

PAGE = "/modules/private"
# What Private needs on: a chat of Themi's own, and an AI that can be at home
COMES_ON = ("web_chat", "openai_compatible")
SERVER_KINDS = (("ollama", "Ollama"), ("lm_studio", "LM Studio"), ("openai_compat", "Another"))
LABEL = "At home"


@dataclass(frozen=True)
class Goes:
    """A module Private keeps off, or a part of one it stops, and why."""

    name: str
    title: str
    why: str


@dataclass(frozen=True)
class LeftOut:
    """Someone who isn't on the website's chat yet, so nothing would reach them."""

    name: str
    joined: bool  # they've a way to sign in, and haven't opened the chat


def capital(words: str) -> str:
    return words[:1].upper() + words[1:]


def goes_by_group(planner: Planner, names: list[str]) -> list[tuple[str, list[Goes]]]:
    known = planner.known
    out = []
    for group in known_groups(known.values()):
        own = [
            Goes(n, known[n].title or n, capital(planner.contacts(n)))
            for n in names
            if n in known and group_of(known[n]).id == group.id
        ]
        if own:
            out.append((group.title, sorted(own, key=lambda g: g.title.lower())))
    return out


def parts_stopped(planner: Planner) -> list[Goes]:
    """What stays on but loses the part of it that goes outside."""
    known = planner.known
    return [
        Goes(n, known[n].title or n, outside.what)
        for n in planner.desired()
        if n in known and (outside := known[n].outside) is not None and outside.when == "part"
    ]


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app
    home = app.router.home or Home()

    def portal() -> Portal:
        return app.services.get(Portal)

    def with_private(on: bool) -> Planner:
        """The setup with Private on or off, to look at: nothing is saved."""
        planner = portal().planner()
        planner.set_private(on)
        if on:
            planner.apply(planner.turn_on_many(COMES_ON))
        return planner

    def module_off(kind: str) -> bool:
        """Whether a server's provider module isn't on yet."""
        loaded = app.services.ai_adapters
        return bool(loaded) and kind not in loaded

    async def servers(member: Member) -> list[ResolvedEntry]:
        """The member's own AI servers that are at home, or another admin's for everyone."""
        found = app.ai_settings.home_servers(member.id)
        out = []
        for entry in found:
            if await home.check(server_url(entry.config.kind, entry.config.base_url)):
                out.append(entry)
        return out

    def can_sign_in(member: Member) -> bool:
        keys = Passkeys(app.store)
        return bool(keys.of(member)) or keys.has_recovery_code(member)

    def left_out(member: Member) -> list[LeftOut]:
        return [
            LeftOut(m.name, can_sign_in(m))
            for m in app.store.list_members()
            if not m.is_child and m.id != member.id and "web_chat" not in m.channels
        ]

    def outside_address() -> str:
        """The website's address when it may be reached from outside, else ""."""
        address = str(app.services.site_url or "")
        # a tailnet's own name says nothing: Tailscale Funnel gives it to the internet too
        return "" if home.is_home(address) and ".ts.net" not in address else address

    async def backups_stop() -> bool:
        backup = getattr(app.services.settings, "backup", None)
        s3 = getattr(backup, "s3", None)
        return s3 is not None and not await home.check(s3.endpoint)

    async def show(
        request: Request, session: Session, problem: str = "", status: int = 200
    ) -> HTMLResponse:
        planner = portal().planner()
        on = planner.private
        ahead = with_private(True)
        already = set(planner.desired())
        medicine = {n for names in app.services.medicine_people for n in names()}
        ring = app.services.phones_ring() if app.services.phones_ring is not None else set()
        response = kit.with_flash(
            request,
            "private.html",
            session,
            on=on,
            waits=planner.draft.private is not None,
            problem=problem,
            goes=goes_by_group(ahead, ahead.held()),
            held=len(ahead.held()),
            parts=parts_stopped(ahead),
            comes=[ahead.known[n].title or n for n in ahead.desired() if n not in already],
            servers=[(e.label, e.config.resolved_model) for e in await servers(session.member)],
            server_kinds=SERVER_KINDS,
            signs_in=can_sign_in(session.member),
            left_out=left_out(session.member),
            medicine=sorted(medicine - ring),
            ring=sorted(ring),
            can_ring=app.services.phones_ring is not None,
            address=outside_address(),
            backups=await backups_stop(),
        )
        response.status_code = status
        return response

    @router.get(PAGE, response_class=HTMLResponse)
    async def private_page(request: Request) -> HTMLResponse:
        return await show(request, kit.admin(request))

    @router.post(f"{PAGE}/server", response_class=HTMLResponse)
    async def add_server(request: Request) -> Response:
        """An AI at home, tried first and then kept as the admin's own. It has no key, so
        with Private on it answers for everyone who has none."""
        session, form = await kit.checked(request, admin=True)
        member = session.member
        kind = str(form.get("kind", ""))
        url = server_url(kind, str(form.get("base_url", "")).strip().rstrip("/") or None)
        model = str(form.get("model", "")).strip()
        if not url or not model:
            return await show(request, session, "It needs its address and a model's name.", 400)
        if not await home.check(url):
            return await show(
                request, session,
                f"{url} isn't at home. A computer on your home network has an address like "
                "http://192.168.1.20:11434/v1.", 400,
            )  # fmt: skip
        labels = {b.label for b in app.ai_settings.backends(member.id)}
        names = [LABEL, *(f"{LABEL} {n}" for n in range(2, 99))]
        label = next(name for name in names if name not in labels)
        with app.db.transaction():
            try:
                backend = app.ai_settings.add_backend(
                    member, member.id, label, kind, model=model, base_url=url, timeout=180,
                    supports_audio=form.get("supports_audio") == "on",
                    supports_images=form.get("supports_images") == "on",
                )  # fmt: skip
            except InvalidValue as exc:
                return await show(request, session, str(exc), 400)
        entry = app.ai_settings.resolve_backend(member.id, backend.id)
        assert entry is not None
        tried = await app.router.test_entry(entry, module_off=module_off(kind))
        if not tried.ok:
            app.ai_settings.remove_backend(member, backend.id)
            return await show(request, session, f"{url} didn't answer: {tried.detail}", 400)
        return kit.redirect(PAGE, f"{model} answered in {tried.seconds:g} s, and is saved.")

    @router.post(PAGE, response_class=HTMLResponse)
    async def switch(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        if not recently_signed_in(session):
            return kit.redirect(PAGE, SIGN_IN_AGAIN)
        on = form.get("to") == "on"
        planner = portal().planner()
        if on == planner.private:
            return kit.redirect(PAGE, f"Private is {'on' if on else 'off'} already.")
        before = planner.draft.switches()
        if on:
            if problem := await in_the_way(session.member):
                return await show(request, session, problem, 400)
            planner.set_private(True)
            planner.apply(planner.turn_on_many(COMES_ON))
            what = "turned Private on"
        else:
            held = planner.held()
            planner.set_private(False)
            what = "turned Private off"
            if planner.config.private:  # not a change taken back before the restart
                stay_off = [n for n in held if form.get(f"on_{n}") != "1"]
                planner.apply(planner.turn_off_many(stay_off))
                back = [n for n in held if n in planner.desired()]
                if back:
                    titles = ", ".join(planner.known[n].title or n for n in back)
                    what += f", with {titles} back on"
        portal().save(planner, session.member, what, before)
        return kit.redirect("/modules", f"Saved: {what}. It changes when Themi restarts.")

    async def in_the_way(member: Member) -> str:
        """Why Private can't be turned on yet; empty when it can."""
        if not can_sign_in(member):
            return "Add a passkey or a recovery code first: Telegram and Google can't sign you in."
        for entry in await servers(member):
            # one try is enough of an answer, though a model being loaded takes a while
            patient = replace(entry.config, timeout=max(entry.config.timeout, 120))
            tried = await app.router.test_entry(
                replace(entry, config=patient), module_off=module_off(entry.config.kind)
            )
            if tried.ok:
                return ""
        return "Themi needs an AI at home that answers, or it couldn't answer anyone."

    return router
