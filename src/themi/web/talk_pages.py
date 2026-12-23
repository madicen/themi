"""Talks (CV7): what each person has thought through with Themi. Only their own.

WS7: a card per talk with where it stands, a filter by status, next steps ticked on the
page, and a talk picked up in chat, marked done or started from here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.core import keys
from themi.core.tools import ToolFailed
from themi.web.kit import Kit

if TYPE_CHECKING:
    from themi.standard.talks import Talk, Talks

SHOWN = {"all": "All", "open": "Going on", "paused": "Paused", "done": "Done"}
CHIPS = {"open": ("Going on", "info"), "paused": ("Paused", ""), "done": ("Done", "good")}


def standing(talk: Talk) -> str:
    """Where a talk stands, in a line."""
    if talk.status == "done":
        return talk.summary or "Done."
    steps = [a for a in talk.actions if "outcome" not in a]
    if steps:
        left = f"{len(steps)} next step{'s' if len(steps) != 1 else ''}"
        return f"Chose {talk.chosen}; {left}" if talk.chosen else left.capitalize()
    if talk.chosen:
        return f"Chose {talk.chosen}"
    if talk.options:
        return f"{len(talk.options)} options so far, nothing chosen yet"
    return "Just started"


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def talks() -> Talks | None:
        return app.services.maybe(keys.talks)

    def in_chat() -> str | None:
        """Where "Pick it up in chat" goes: the website's chat when it's on."""
        return "/chat" if "web_chat" in app.channel.channels else None

    @router.get("/talks", response_class=HTMLResponse)
    def talks_page(request: Request, show: str = "all") -> HTMLResponse:
        session = kit.current(request)
        t = talks()
        every = t.of(session.member) if t is not None else []
        show = show if show in SHOWN else "all"
        shown = [x for x in every if show == "all" or x.status == show]
        counts = {k: sum(1 for x in every if k == "all" or x.status == k) for k in SHOWN}
        return kit.with_flash(
            request, "talks.html", session, talks=shown, show=show, choices=SHOWN,
            counts=counts, chips=CHIPS, standing=standing, chat=in_chat(),
        )  # fmt: skip

    @router.post("/talks/start")
    async def start(request: Request) -> Response:
        """Think something through, without knowing /think: the same start as the command."""
        session, form = await kit.checked(request)
        t = talks()
        topic = " ".join(str(form.get("topic", "")).split())[:200]
        if t is None:
            return kit.redirect("/talks", "Talks aren't on here.")
        if not topic:
            return kit.redirect("/talks", "Say what it's about first.")
        await t.on_command(session.member, topic)
        where = in_chat()
        if where:
            return kit.redirect(where, "")
        return kit.redirect("/talks", f"Started a talk about {topic}. Themi asked in chat.")

    async def one(request: Request, talk_id: int) -> tuple[Talks | None, Any, bool]:
        session, _ = await kit.checked(request)
        t = talks()
        if t is None:
            return None, session, False
        try:
            mine = t.get(talk_id).member_id == session.member.id
        except ToolFailed:
            mine = False
        return t, session, mine

    @router.post("/talks/{talk_id:int}/steps/{n:int}")
    async def tick(request: Request, talk_id: int, n: int) -> Response:
        t, session, mine = await one(request, talk_id)
        if t is None or not mine:
            return kit.redirect("/talks", "That talk isn't one of yours.")
        await t.tick_step(session.member, talk_id, n)
        return kit.redirect(f"/talks?open={talk_id}#talk-{talk_id}")

    @router.post("/talks/{talk_id:int}/pick-up")
    async def pick_up(request: Request, talk_id: int) -> Response:
        t, session, mine = await one(request, talk_id)
        if t is None or not mine:
            return kit.redirect("/talks", "That talk isn't one of yours.")
        talk = await t.pick_up(session.member, talk_id)
        if talk is None:
            return kit.redirect("/talks", "That talk is done.")
        where = in_chat()
        if where:
            return kit.redirect(where, "")
        return kit.redirect("/talks", f"Back to {talk.topic}: Themi asked in chat where you were.")

    @router.post("/talks/{talk_id:int}/done")
    async def done(request: Request, talk_id: int) -> Response:
        t, session, mine = await one(request, talk_id)
        if t is None or not mine:
            return kit.redirect("/talks", "That talk isn't one of yours.")
        talk = await t.mark_done(session.member, talk_id)
        if talk is None:
            return kit.redirect("/talks", "That talk is done already.")
        return kit.redirect(
            f"/talks#talk-{talk_id}", f"Done: {talk.topic}. Themi sent the summary."
        )

    return router
