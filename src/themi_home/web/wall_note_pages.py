"""Answers to what the wall says: the note at the top (WL5b) and the alerts (WA2)."""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from datetime import timedelta

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi_home import keys
from themi_home.wall_alerts import (
    ANSWERS,
    CANCEL,
    SKIP_STOP,
    answer_alert,
    answer_parcel,
    cancel_timer,
)
from themi_home.wall_desk import Desk
from themi_home.wall_view import WallItem
from themi_home.wall_views import note_view

log = logging.getLogger(__name__)
LATER_TONIGHT = 21  # WL5b: "Later tonight" brings the note back at 9 pm
QUIET_ALERT_HOURS = 12  # an alert's "Got it": quiet for the rest of it, or this long


def routes(desk: Desk) -> APIRouter:
    router = APIRouter()
    kit, services = desk.kit, desk.services

    @router.get("/wall/view/note", response_class=HTMLResponse)
    def note_page(request: Request) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        found = note_view(desk.views())
        return desk.sheet(request, "_view_note.html", view=found) if found else HTMLResponse("")

    @router.post("/wall/view/note", response_class=HTMLResponse)
    async def note_answer(request: Request) -> Response:
        """They're in (asks who; Both of us), Later tonight (back at 9 pm), In the morning
        (off the wall until then: the morning message has it), Got it (an alert); F59d: the
        card's ✕ ("dismiss"), quiet as In the morning or Got it, with no sheet."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        view = desk.view()
        note = view.note()
        found = note_view(desk.views())
        if note is None or found is None:
            return HTMLResponse("")
        answer = form.get("answer", "")
        now = view.now()
        people = {m.id: m for m in view.people()}
        if answer == "done" and note.task_id is not None:
            if note.both and not form.get("by"):
                return desk.sheet(request, "_view_note.html", view=replace(found, asking=True))
            raw = form.get("by", "")
            by = (
                next(iter(people.values()), None)
                if raw == "both"
                else people.get(int(raw))
                if raw.isdigit()
                else people.get(note.assignee or 0)
            )
            if by is None:
                return desk.sheet(request, "_view_note.html", view=found)
            await desk.tick(by, note.key, WallItem(note.key, note.text.split(" is still")[0]))
            thanks = "Thank you, both." if len(people) == 2 else "Thank you, all."
            said = thanks if raw == "both" else f"Thank you, {by.name}."
        elif answer == "later":
            later = now.replace(hour=LATER_TONIGHT, minute=0, second=0, microsecond=0)
            view.quiet(note.key, later if later > now else now + timedelta(hours=1))
            said = f"I'll leave it for now. The note comes back around {LATER_TONIGHT - 12} pm."
        elif answer == "morning":
            morning = (now + timedelta(days=1)).replace(hour=6, minute=0, second=0, microsecond=0)
            view.quiet(note.key, morning)
            said = "Morning it is. It'll be in the morning message, not on the wall tonight."
        elif answer == "ok":
            if note.later:  # FR4: a fridge note's Got it is for the rest of its day
                view.quiet(note.key, now.replace(hour=0, minute=0) + timedelta(days=1, hours=6))
            else:
                view.quiet(note.key, now + timedelta(hours=QUIET_ALERT_HOURS))
            said = "Got it."
        elif answer == "dismiss":  # F59d (idea #256): the note's ✕, with no sheet
            if note.task_id is not None or note.later:  # as "In the morning" (FR4: or Got it)
                until = (now + timedelta(days=1)).replace(hour=6, minute=0, second=0, microsecond=0)
            else:  # as "Got it"
                until = now + timedelta(hours=QUIET_ALERT_HOURS)
            view.quiet(note.key, until)
            response = HTMLResponse("")
            response.headers["HX-Trigger"] = "wall-refresh"
            return response
        else:
            return desk.sheet(request, "_view_note.html", view=found)
        response = desk.sheet(request, "_view_note.html", view=replace(found, said=said))
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    @router.post("/wall/alert", response_class=HTMLResponse)
    async def alert_answer(request: Request) -> Response:
        """WA2: a tap on an alert card (We're off, Quiet, Not going, Got it). Kept for every
        frame; nothing is sent or changed elsewhere, but for Cancel on a running timer (F84).
        The alerts come back redrawn."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        key, answer = form.get("key", ""), form.get("answer", "")
        view = desk.view()
        card = next((a for a in view.alerts() if key == a.key or key in a.parts), None)
        if answer in ANSWERS and card is not None:
            if card.kind == "parcel":  # PD4: the parcels remember, not the card
                await answer_parcel(services, key, answer, card)
            elif answer == SKIP_STOP and card.kind == "leave":  # RS6: the plan, not the card
                travel = services.maybe(keys.travel)
                if travel is not None:
                    await travel.skip_stop(card.key.removeprefix("leave:"))
            elif answer == CANCEL:  # F84: the timer itself, so every screen agrees
                if card.kind == "kitchen" and any(b.answer == CANCEL for b in card.buttons):
                    await cancel_timer(services, card.key)
            else:
                answer_alert(services, key, answer)
        return kit.page(request, "wall/_alerts.html", screen=desk.view().screen())

    @router.post("/wall/alert/sound")
    async def alert_sound(request: Request) -> Response:
        """WA5: whether a trill played on the frame, and the browser's reason when it didn't
        ("NotAllowedError": no touch yet), so a silent frame can be read from the log."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        sound = re.sub(r"[^a-z-]", "", form.get("sound", ""))[:20]
        outcome = " ".join(form.get("outcome", "").split())[:40]
        detail = " ".join(form.get("detail", "").split())[:160]
        log.info("Wall sound %s: %s %s", sound, outcome, detail)
        return Response(status_code=204)

    return router
