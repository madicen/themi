"""CR20b: a chat with Themi on the website (`/chat`), as a channel. For someone who uses only
the site, or who'd rather type at a computer: what they write goes to the agent like a
Telegram message, and Themi's answers and nudges come back here, buttons as buttons.

Opening the page puts them on the channel (an identity, "web_chat"), so Themi can reach
them here. What they ask here is answered here (CH2), and it's in the one conversation the
agent reads (CH1). The channel itself is `themi.channels.page_chat`, shared by every page like it.

WC1: what the simulator showed, for the family. The conversation updates itself (the page
polls `/chat/log`, which answers 204 while nothing changed), sending doesn't reload the page,
"Themi is typing…" shows while it answers, edits are marked, reactions go both ways (theirs
on Themi's messages are `reaction` events, as on Telegram), and a message can reply to
another. Without JavaScript the page still works with plain forms.

CH5: what Telegram does, here too: pictures (chosen, pasted or dropped, several as one
message) and voice notes to Themi, its pictures and files, its commands under "/", and a
Mini App's page as a link. The family group is Telegram's own.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from themi import clock
from themi.accounts import AccountStore, Member
from themi.channels.events import VoiceNote
from themi.channels.outbox import Priority
from themi.channels.page_chat import REACTIONS, ChatMessage, PageChat, pictures_in
from themi.channels.surfaces import WEB_FIRST, answers_on
from themi.core.approvals import ApprovalsUI
from themi.core.capabilities import PICTURES, VOICE_NOTES
from themi.migration import ownership as own
from themi.modules import Module, ModuleContext, Outside, icons
from themi.modules.groups import TALKING
from themi.modules.web import MenuEntry
from themi.standard.web_chat_push import WebPush, device_name, read_address
from themi.web.auth import COOKIE_NAME

if TYPE_CHECKING:
    from themi.web.kit import Kit

NAME = "web_chat"
MAX_AUDIO = 2_000_000  # about 30 s of compressed speech, with room to spare
FOUND = 20  # WS6: a search shows this many
SUGGESTIONS = ("What's on tomorrow?", "Add to groceries: ", "Help me think something through: ")
REACTION_TITLES = {
    "👍": "Good answer",
    "👎": "Wrong answer",
    "✅": "Yes (approves a card)",
    "💤": "Later (snoozes a card)",
}


class WebChatChannel(PageChat):
    def __init__(self, store: AccountStore) -> None:
        super().__init__(store, NAME, "web_chat_messages", "web_chat_files", WEB_FIRST)


def _version(values: dict[str, Any]) -> str:
    """Changes whenever what the log shows does: a message, an edit, a reaction, typing."""
    waiting = [(a.id, a.status) for a in values["waiting"]]
    seen = repr((values["messages"], waiting, values["typing"], values["notice"]))
    return hashlib.sha256(seen.encode()).hexdigest()[:16]


def day_marks(
    messages: Sequence[ChatMessage], store: AccountStore, now: datetime
) -> dict[int, str]:
    """WS6: the first message of each day, by id -> "Today", "Yesterday" or "Mon 21 Dec"."""
    family = store.get_family()
    tz = ZoneInfo(family.timezone if family else "UTC")
    today = now.astimezone(tz).date()
    marks: dict[int, str] = {}
    last = None
    for m in messages:
        day = datetime.fromisoformat(m.created_at).astimezone(tz).date()
        if day != last:
            gap = (today - day).days
            marks[m.id] = "Today" if gap == 0 else "Yesterday" if gap == 1 else f"{day:%a %-d %b}"
            last = day
    return marks


def routes(kit: Kit) -> APIRouter:
    from themi.web import visits

    router = APIRouter()
    chat: WebChatChannel = kit.app.services.get(WebChatChannel)
    approvals: ApprovalsUI = kit.app.services.get(ApprovalsUI)
    push: WebPush = kit.app.services.get(WebPush)

    def shared(request: Request) -> bool:
        return any(on(request) for on in kit.app.services.shared_screens)

    def log_values(member: Member, notice: str = "") -> dict[str, Any]:
        messages = chat.messages(member)
        return {
            "messages": messages,
            "days": day_marks(messages, kit.app.store, clock.now()),
            "waiting": approvals.waiting_cards(member, {m.id for m in messages}),
            "typing": chat.is_typing(member),
            "notice": notice,
            "reactions": REACTIONS,
            "reaction_titles": REACTION_TITLES,
        }

    def the_log(request: Request, session: Any, notice: str = "") -> HTMLResponse:
        """The conversation as a fragment, carrying its version for the next poll."""
        chat.saw(session.member)
        values = log_values(session.member, notice)
        return kit.page(
            request, "_chat_log.html", member=session.member, csrf=session.csrf_token,
            version=_version(values), **values,
        )  # fmt: skip

    def htmx(request: Request) -> bool:
        return bool(request.headers.get("HX-Request"))

    @router.get("/chat", response_class=HTMLResponse)
    def chat_page(
        request: Request, reply: int | None = None, say: str = "", q: str = ""
    ) -> HTMLResponse:
        """`say`: words to start the box with (WS2: "Change it" on Home's card). `q`: WS6's
        search of the chat."""
        session = kit.current(request)
        member = chat.join(session.member)
        chat.saw(member)
        quote = chat.quote(member, reply)
        values = log_values(member)
        q = " ".join(q.split())[:80]
        return kit.with_flash(
            request, "chat.html", session, version=_version(values),
            reply_to=reply if quote else None, reply_quote=quote, say=say[:500], q=q,
            found=chat.search(member, q, FOUND) if q else [], suggestions=SUGGESTIONS,
            commands=chat.commands or kit.app.services.command_menu(),
            can_hear=VOICE_NOTES in kit.app.services.capabilities,
            can_see=PICTURES in kit.app.services.capabilities,
            shown={m.id for m in values["messages"]}, **values,
        )  # fmt: skip

    @router.get("/chat/log")
    def chat_log(request: Request, v: str = "") -> Response:
        """The conversation for the page's poll; 204 while it hasn't changed."""
        session = kit.current(request)
        if v and v == _version(log_values(session.member)):
            return Response(status_code=204)
        return the_log(request, session)

    @router.post("/chat")
    async def say(request: Request) -> Response:
        session, form = await kit.checked(request)
        text = str(form.get("text", "")).replace("\r\n", "\n").strip()  # a form's line ends
        reply = str(form.get("reply_to", "")).strip()
        reply_to = int(reply) if reply.isdigit() else None
        pictures, notice = await pictures_in(await request.form())
        if session.visit is not None and visits.refused_command(text):  # AP4
            text, notice = "", "Ask for that on your own phone: it's a link to sign in with."
        push.wrote(session.member.id)
        if text or pictures:
            await chat.receive(
                session.member, text, reply_to, wait=not htmx(request), pictures=pictures
            )
        if htmx(request):
            return the_log(request, session, notice)
        return kit.redirect("/chat#latest", notice)

    @router.post("/chat/say")
    async def voice(request: Request) -> Response:
        """CH5: a clip from the page's mic; the agent transcribes it."""
        session, form = await kit.checked(request)
        push.wrote(session.member.id)
        clip, data, mime_type = form.get("audio"), b"", ""
        if clip is not None and not isinstance(clip, str):
            data = await clip.read(MAX_AUDIO + 1)
            mime_type = (clip.content_type or "").split(";")[0].strip() or "audio/webm"
        if not data or len(data) > MAX_AUDIO:
            return the_log(request, session, "No sound came through. Try again, or type it.")
        reply = str(form.get("reply_to", "")).strip()
        await chat.hear(
            session.member,
            VoiceNote(data, mime_type, 0),
            int(reply) if reply.isdigit() else None,
            wait=False,
        )
        return the_log(request, session)

    @router.get("/chat/file/{file_id:int}")
    def chat_file(request: Request, file_id: int) -> Response:
        """CH5: a picture or file Themi sent, for the person it's for alone."""
        found = chat.file(kit.current(request).member, file_id)
        if found is None:
            return HTMLResponse("", status_code=404)
        file, data = found
        headers = {"Cache-Control": "private, max-age=86400"}
        if not file.is_picture:
            headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(file.name)}"
        return Response(data, media_type=file.mime_type, headers=headers)

    @router.post("/chat/waiting/{action_id:int}")
    async def answer(request: Request, action_id: int) -> Response:
        """CH4: a card that went to another surface, answered here."""
        session, form = await kit.checked(request)
        decision = str(form.get("answer", ""))
        said = await approvals.answer_on(NAME, session.member, action_id, decision)
        if htmx(request):
            return the_log(request, session, said)
        return kit.redirect("/chat#latest", said)

    @router.post("/chat/{message_id:int}/react")
    async def react(request: Request, message_id: int) -> Response:
        session, form = await kit.checked(request)
        if not await chat.react_as(session.member, message_id, str(form.get("emoji", ""))):
            gone = "That message isn't there any more."
            return the_log(request, session, gone) if htmx(request) else kit.redirect("/chat", gone)
        if htmx(request):
            return the_log(request, session)
        return kit.redirect(f"/chat#m{message_id}", "")

    @router.post("/chat/{message_id:int}/{index:int}")
    async def tap(request: Request, message_id: int, index: int) -> Response:
        session, _ = await kit.checked(request)
        push.wrote(session.member.id)
        if not await chat.press(session.member, message_id, index, wait=not htmx(request)):
            gone = "That button isn't there any more."
            return the_log(request, session, gone) if htmx(request) else kit.redirect("/chat", gone)
        if htmx(request):
            return the_log(request, session)
        return kit.redirect("/chat#latest", "")

    # ----- AP8b: notifications ----------------------------------------------------------

    @router.get("/chat/notifications", response_class=HTMLResponse)
    def notifications(request: Request) -> HTMLResponse:
        from themi.channels.channel_set import SPOKEN

        session = kit.current(request)
        surfaces = kit.app.channel.surfaces(session.member)
        first = surfaces[0] if surfaces and surfaces[0] != NAME else ""
        return kit.with_flash(
            request, "notifications.html", session, shared=shared(request),
            push_key=push.public_key(), phones=push.phones(session.member.id),
            elsewhere=SPOKEN.get(first, first),
        )  # fmt: skip

    @router.post("/chat/notifications/on")
    async def notifications_on(request: Request) -> Response:
        """From a press on their own phone; and, with `phone`, from a page opened there
        later, whose push address may have changed."""
        session, form = await kit.checked(request)
        if shared(request):
            return JSONResponse({"error": "This screen is for everyone here."}, status_code=403)
        address = read_address(*(str(form.get(k, "")) for k in ("url", "key", "auth")))
        if address is None:
            return JSONResponse({"error": "That isn't a push address."}, status_code=400)
        cookie = request.cookies.get(COOKIE_NAME) or ""
        phone = str(form.get("phone", ""))
        if phone.isdigit():
            on = push.refresh(session.member, int(phone), address, cookie)
            return JSONResponse({"phone": int(phone) if on else None})
        name = device_name(request.headers.get("user-agent", ""))
        made = push.turn_on(chat.join(session.member), address, name, cookie)
        if made is None:
            return JSONResponse({"error": "Turn one off first."}, status_code=409)
        with answers_on(session.member.id, NAME):  # it shows on the phone, which proves it works
            await kit.app.services.outbox.send(
                session.member, f"Notifications are on for this {name}." if name != "A browser"
                else "Notifications are on for this browser.", priority=Priority.REPLY,
            )  # fmt: skip
        return JSONResponse({"phone": made})

    @router.post("/chat/notifications/{phone_id:int}/off")
    async def notifications_off(request: Request, phone_id: int) -> Response:
        session, _ = await kit.checked(request)
        push.turn_off(session.member, phone_id)
        return kit.redirect("/chat/notifications", "Turned off.")

    return router


class WebChatModule(Module):
    """A chat with Themi on the website."""

    name = NAME
    title = "Website chat"
    group = TALKING
    icon = icons.GLOBE
    summary = "Anyone here can chat with Themi on its website."
    outside = Outside(
        "Apple's, Google's, Mozilla's or Microsoft's push server",
        "chosen",
        "notifications someone turns on for their own phone, encrypted so it can't read them",
    )
    kind = "channel"
    migrations = Path(__file__).parent / "web_chat_schema"
    ownership = own.tables(  # MG1
        {
            "web_chat_messages": own.member(choice=own.HISTORY),
            "web_chat_files": own.local(),  # CH5: pictures Themi sent, for a month
            "web_push_phones": own.local(),  # AP8b: a browser's address, for this Themi's key
            "web_push_key": own.LOCAL,
            "web_push_waiting": own.local_via("web_push_phones", "phone_id"),
        }
    )
    website = "Anyone can talk to Themi on the Chat page (/chat)."

    def install(self, ctx: ModuleContext) -> None:

        channel = ctx.provide(WebChatChannel(ctx.services.store))
        ctx.channel(NAME, channel)
        push = ctx.provide(WebPush(ctx.services.store))  # AP8b
        channel.sent_listeners.append(push.message)
        ctx.services.sign_out_listeners.append(push.signed_out)
        ctx.services.phones_ring = push.names
        ctx.services.not_in_visits.append("/chat/notifications")
        ctx.on_shutdown("web_push", push.settle)
        ctx.periodic("web_push", timedelta(minutes=1), lambda: push.try_again(channel.unseen_text))
        ctx.web(
            routes,
            MenuEntry(
                "/chat",
                "Chat",
                "Talk with Themi here",
                10,
                icons.CHAT,
                badge=lambda member: channel.unseen(member.id),
            ),
        )
