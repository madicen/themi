"""Talk to Themi from the wall (F59g), and a Tween's privacy page (KT1)."""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import Member
from themi.core import choice_cards
from themi_home import keys, wall_talk
from themi_home.wall_desk import Desk


class Talkers:
    """Who's talking at the wall, for Talk and the body double: both ask "Who's this?" once."""

    def __init__(self, desk: Desk) -> None:
        self.desk = desk
        self.services = desk.services
        self.talking = wall_talk.Talking()
        self.answering = self.services.get(wall_talk.Answering)

    def school_talk(self) -> Any:
        school = self.services.maybe(keys.school_jobs)
        return school.talk if school is not None else None

    def her_talk(self) -> list[Any]:
        """KS3: the School age children who may talk at the wall."""
        talk = self.school_talk()
        return talk.talkers() if talk is not None else []

    def in_tween(self, child_id: int) -> bool:
        children = self.services.maybe(keys.children)
        return children is not None and children.in_stage(child_id, "tween")

    def child_of(self, member: Member) -> Any:
        return next((c for c in self.her_talk() if c.id == member.id), None)

    async def hand_over(self, event: Any) -> None:
        handler = getattr(self.desk.kit.app.channel, "handler", None)
        if event is not None and handler is not None:
            await handler.handle(event, self.desk.kit.app.channel)

    def speaker(self, member_id: str) -> Member | None:
        people = {m.id: m for m in self.desk.view().people()}
        if not member_id.isdigit():
            return None
        if int(member_id) in people:
            return people[int(member_id)]
        child = next((c for c in self.her_talk() if c.id == int(member_id)), None)
        return self.services.store.get_member(child.id) if child is not None else None

    async def hear(self, child: Any, audio: bytes, mime: str) -> str:
        """KS3: a child's clip, transcribed through a guardian's AI (she has none); the words
        go no further than her answer."""
        from themi.ai.settings import AITask
        from themi.core.heard_names import names_to_hear

        if not audio or len(audio) > wall_talk.MAX_AUDIO:
            return ""
        guardians = self.services.get(keys.children).guardians(child.id)
        if not guardians:
            return ""
        client = self.services.router.client_for(guardians[0].id, AITask.TRANSCRIPTION)
        try:
            names = names_to_hear(self.services, guardians[0])  # F101m
            return (await client.transcribe(audio, mime, names=names)).text.strip()
        except Exception:  # nothing heard: the sheet says so
            return ""

    def tween_of(self, member_id: str) -> Any:
        privacy = self.services.maybe(keys.tween_privacy)
        child = next((c for c in self.her_talk() if str(c.id) == member_id), None)
        if privacy is None or child is None or not privacy.is_tween(child.id):
            return None
        return child


def routes(desk: Desk, talkers: Talkers) -> APIRouter:
    router = APIRouter()
    kit, services = desk.kit, desk.services

    def talk_sheet(
        request: Request, token: str, member_id: int | None = None, missed: bool = False
    ) -> Response:
        """The sheet: "Who's this?" until someone's chosen, then their exchange today."""
        view = desk.view()
        people = view.people()
        chosen = member_id if member_id is not None else talkers.talking.who(token)
        member = next((m for m in people if m.id == chosen), None)
        kids = talkers.her_talk()
        child = next((c for c in kids if c.id == chosen), None) if member is None else None
        if child is not None:  # KS3: her exchange today, held in memory only
            member = services.store.get_member(child.id)
        if member is not None:
            talkers.talking.keep(token, member.id)
        if child is not None:
            found: tuple[wall_talk.TalkLine, ...] = tuple(
                wall_talk.TalkLine(line.mine, line.text)
                for line in talkers.school_talk().lines(child.id)
            )
        else:
            found = wall_talk.lines(services, member, view.tz()) if member else ()
        working = member is not None and talkers.answering.busy(member.id)
        tones = {c.member_id: c.tone for c in view.columns() if c.child}
        privacy = services.maybe(keys.tween_privacy)
        return desk.sheet(
            request, "_view_talk.html", member=member, lines=found, missed=missed,
            working=working,
            her_privacy=child is not None and privacy is not None and privacy.is_tween(child.id),
            people=[(m.id, m.name, view.tone_of(m)) for m in people]
            + [(c.id, c.called, tones.get(c.id, "p0")) for c in kids],
        )  # fmt: skip

    def privacy_sheet(request: Request, child: Any, said: str = "") -> Response:
        """KT1: her privacy page: who sees each kind she keeps, the two fixed rows, what's
        kept about her by kind, and every safety note sent."""
        from themi_home import tween

        privacy = services.get(keys.tween_privacy)
        children = services.get(keys.children)
        return desk.sheet(
            request, "_view_privacy.html", child=child, choices=privacy.choices(child.id),
            scopes=tween.SCOPE_WORDS, fixed=tween.FIXED, safety_words=tween.SAFETY_WORDS,
            kept=[w for _, w in children.kept_about(child)],
            log=privacy.safety_log(child.id), tz=desk.view().tz(), said=said,
        )  # fmt: skip

    @router.get("/wall/privacy", response_class=HTMLResponse)
    def privacy_page(request: Request, member: str = "") -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        child = talkers.tween_of(member)
        if child is None:
            return HTMLResponse("", status_code=404)
        return privacy_sheet(request, child)

    @router.post("/wall/privacy", response_class=HTMLResponse)
    async def privacy_choose(request: Request) -> Response:
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        child = talkers.tween_of(form.get("member", ""))
        if child is None:
            return HTMLResponse("", status_code=404)
        privacy = services.get(keys.tween_privacy)
        privacy.choose(child, form.get("kind", ""), form.get("scope", ""))
        return privacy_sheet(request, child, said="Changed.")

    @router.get("/wall/talk", response_class=HTMLResponse)
    def talk_page(request: Request, member: str = "") -> Response:
        token = desk.viewer(request)
        if token is None:
            return desk.gone()
        if member == "0":  # "Not you?": ask again
            talkers.talking.forget(token)
            return talk_sheet(request, token)
        if member:
            chosen = talkers.speaker(member)
            if chosen is None:
                return HTMLResponse("", status_code=404)
            return talk_sheet(request, token, chosen.id)
        return talk_sheet(request, token)

    @router.get("/wall/talk/lines", response_class=HTMLResponse)
    def talk_lines(request: Request, member: str = "") -> Response:
        """The exchange alone, for the open sheet's poll."""
        if desk.viewer(request) is None:
            return desk.gone()
        chosen = talkers.speaker(member)
        if chosen is None:
            return HTMLResponse("", status_code=404)
        found = wall_talk.lines(services, chosen, desk.view().tz())
        return kit.page(
            request, "wall/_talk_lines.html", member=chosen, lines=found,
            working=talkers.answering.busy(chosen.id),
        )  # fmt: skip

    @router.post("/wall/talk", response_class=HTMLResponse)
    async def talk(request: Request) -> Response:
        form = await desk.posted(request)
        token = desk.viewer(request)
        if form is None or token is None:
            return desk.gone()
        if not form.get("member"):
            return HTMLResponse("Who's talking?", status_code=400)
        member = talkers.speaker(form["member"])
        if member is None:
            return HTMLResponse("", status_code=404)
        child = talkers.child_of(member)
        if child is not None:  # KS3: answered here, within her grants; never the agent
            talkers.school_talk().answer(child, str(form.get("text", ""))[: wall_talk.MAX_TEXT])
            await talkers.school_talk().settle()  # KT7: what the answer staged
            return talk_sheet(request, token, member.id)
        if form.get("tap"):  # F103g: a button of the card that's waiting, on the sheet
            card = choice_cards.waiting(services, member)
            here = card is not None and any(form["tap"] == t for t, _ in card.choices)
            tap = (
                choice_cards.press(services, member, form["tap"], from_page=True) if here else None
            )
            await talkers.hand_over(tap)
            return talk_sheet(request, token, member.id)
        event = wall_talk.typed(services, member, form.get("text", ""))
        if event is not None:  # F80c: answered in the background; the poll brings it
            talkers.answering.start(member.id, lambda: talkers.hand_over(event))
        return talk_sheet(request, token, member.id)

    @router.post("/wall/say", response_class=HTMLResponse)
    async def say(request: Request) -> Response:
        """A clip from the sheet's mic (multipart: `member`, `audio`)."""
        token = desk.viewer(request)
        if token is None:
            return desk.gone()
        form = await request.form()
        submitted = str(form.get("csrf") or request.headers.get("X-CSRF-Token") or "")
        if not submitted or not hmac.compare_digest(token, submitted):
            raise PermissionError("missing or wrong CSRF token")
        member = talkers.speaker(str(form.get("member", "")))
        if member is None:
            return HTMLResponse("Who's talking?", status_code=400)
        clip = form.get("audio")
        if clip is None or isinstance(clip, str):
            return HTMLResponse("No sound came through.", status_code=400)
        audio = await clip.read()
        child = talkers.child_of(member)
        if child is not None:  # KS3: only transcribed, then answered within her grants
            heard_text = await talkers.hear(child, audio, clip.content_type or "audio/webm")
            if heard_text:
                talkers.school_talk().answer(child, heard_text)
                await talkers.school_talk().settle()
            return talk_sheet(request, token, member.id, missed=not heard_text)
        db = services.store.db
        mark = db.scalar("SELECT COALESCE(MAX(id), 0) FROM message_log")
        await talkers.hand_over(wall_talk.said(member, audio, clip.content_type or "audio/webm"))
        heard = db.one(  # F60d: nothing heard says so on the sheet, not only in Telegram
            "SELECT 1 FROM message_log WHERE id > ? AND member_id = ? "
            "AND kind IN ('transcript', 'aside')",
            (mark, member.id),
        )
        return talk_sheet(request, token, member.id, missed=heard is None)

    return router
