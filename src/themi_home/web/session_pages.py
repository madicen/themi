"""The body double session page (BD3a): one full-screen page, their own session only.

Signed in as the site is, or, opened from Telegram as a Mini App, by the `initData`
Telegram signs (checked with the bot's token, under a minute old, the member found by
their Telegram id; anything else is 403). The page shows the mode, what it's for, the
timer (counted in the browser from the server's times: the server is the truth), the step
in Guided, and the same buttons as chat, which post to the same `BodyDouble` methods. It
polls `/session/state` every 5 seconds, so a tap in chat shows on the page and the reverse.
Nothing about energy is ever on it.

CK1: `/session` is one entry point, not one screen. It opens whatever session is going on:
a body double session gets this page, a cooking session the cook screen (`cook.html`).
They share only the plumbing: sign-in, polling `/session/state`, the chameleon, music and
chat. Cooking and body double sessions are separate tables, so their ids collide: the cook
screen's taps go to `/session/cook/{id}/act`.
"""

from __future__ import annotations

import contextlib
import logging
import re
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from themi.accounts.preferences import Preferences
from themi.accounts.store import InvalidValue
from themi.web.auth import COOKIE_NAME, SESSION_TTL, Session
from themi.web.kit import Kit, NotSignedIn
from themi_home import keys
from themi_home.session_look import next_size
from themi_home.wall_visits import WallVisits

log = logging.getLogger(__name__)
# A tap from a phone (the Mini App, or a phone's browser): Spotify plays on that phone
PHONE = re.compile(r"iPhone|Android.*Mobile|Windows Phone", re.IGNORECASE)


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def body_double() -> Any:
        return app.services.maybe(keys.body_double)

    def cooking() -> Any:
        return app.services.maybe(keys.cooking)

    def page(request: Request, name: str = "session.html", **values: Any) -> HTMLResponse:
        response = kit.page(request, name, **values)
        response.headers["X-Themi-Page"] = "session"  # may be framed by Telegram's web app
        return response

    def cook_only(signed: Session) -> bool:
        """AP6: a visit to the cook screen, on a wall frame."""
        return signed.visit is not None and bool(signed.visit.only)

    def current_state(signed: Session, *, seen: bool = False) -> dict[str, Any]:
        """The session going on, in the plan's order: a body double session, else cooking,
        else none. `seen`: the page asked, so it's open and chat stays quiet (CK13)."""
        member = signed.member
        bd = body_double() if not cook_only(signed) else None
        state: dict[str, Any] = bd.state(member) if bd is not None else {"active": False}
        if seen and state.get("active") and bd is not None:
            bd.seen(member)
        if not state.get("active") and cooking() is not None:
            state = cooking().state(member)
            if seen and state.get("active"):
                cooking().seen(member)
        if state.get("kind") == "cooking":
            visits = app.services.maybe(WallVisits)
            if cook_only(signed):  # everyone can see it: not what they say on their phone
                found = cooking().get(state["id"])
                state["chat"] = cooking().page_chat(found, from_here=True) if found else []
            elif visits is not None and visits.cooks_on_a_frame(member):
                state["quiet"] = True  # the frame's cook screen chimes for them
        return state

    @router.get("/session", response_class=HTMLResponse)
    async def session_page(request: Request, ticket: str = "") -> Response:
        token = ""
        # AP4: a visit never turns into a signed-in screen
        visiting = kit.auth.visit_back(request.cookies.get(COOKIE_NAME)) is not None
        member = kit.auth.consume_link(ticket) if ticket and not visiting else None
        if member is not None:  # signed in from Telegram: the page carries the session
            token = kit.auth.start_session(member)
            signed = kit.auth.session(token)
        else:
            try:
                signed = kit.current(request)
            except NotSignedIn:  # opened from Telegram: the page signs in with initData
                if visiting:  # AP6: over, so back to its screen
                    raise
                return page(request, member=None, csrf="", state=None, session_token="")
        assert signed is not None
        if cooking() is not None:
            await cooking().prepare(signed.member)  # CK2: the step links, once per recipe
        state = current_state(signed)
        if signed.visit is not None and cook_only(signed) and not state.get("active"):
            kit.auth.end_session(request.cookies.get(COOKIE_NAME))  # AP6: done cooking
            return kit.redirect(signed.visit.back)
        name = "cook.html" if state.get("kind") == "cooking" else "session.html"
        response = page(request, name, member=signed.member, csrf=signed.csrf_token,
                        state=state, session_token=token)  # fmt: skip
        if token:  # the cookie too, for a browser that keeps it
            response.set_cookie(
                COOKIE_NAME, token, max_age=int(SESSION_TTL.total_seconds()), httponly=True,
                samesite="lax", secure=kit.ctx.secure_cookies,
            )  # fmt: skip
        return response

    @router.get("/session/manifest.webmanifest")
    def manifest() -> JSONResponse:
        """CK11: the kitchen tablet. Added to a home screen, /session opens as its own app
        with no browser bars (full screen where the browser allows it). Nothing private."""
        from themi.web.kit import asset

        def icon(name: str, size: int, purpose: str) -> dict[str, str]:
            return {"src": asset(f"home/icons/{name}", kit.static_folders),
                    "sizes": f"{size}x{size}", "type": "image/png", "purpose": purpose}  # fmt: skip

        return JSONResponse(
            {
                "name": "Themi",
                "short_name": "Themi",
                "id": "/session",
                "start_url": "/session",
                "scope": "/session",
                "display": "standalone",
                "display_override": ["fullscreen", "standalone"],
                "background_color": "#faf8f5",
                "theme_color": "#3d6f6a",
                "icons": [
                    icon("icon-192.png", 192, "any maskable"),
                    icon("icon-512.png", 512, "any maskable"),
                ],
            },
            media_type="application/manifest+json",
        )

    @router.post("/session/telegram")
    async def telegram_sign_in(request: Request) -> Response:
        form = dict(await request.form())
        channel = app.channel.get("telegram")  # CR20b: the Mini App is Telegram's
        check = getattr(channel, "web_app_user", None)
        user_id = check(str(form.get("init_data", ""))) if check is not None else None
        member = app.store.member_by_telegram(user_id) if user_id is not None else None
        if member is None:
            return Response(status_code=403)
        # A one-time ticket (a sign-in link's token: once, 10 minutes) for the page's
        # address, not a cookie: Telegram's in-app browser may drop cookies (bug 2026-11-07).
        ticket = kit.auth.create_link_token(member)
        return JSONResponse({"ticket": ticket}, headers={"Cache-Control": "no-store"})

    @router.post("/session/report")
    async def page_report(request: Request) -> Response:
        """What went wrong on the page itself (a script error, a refused request), so a
        problem in Telegram's in-app browser shows in the server's log. Short text only."""
        body = (await request.body())[:500].decode("utf-8", "replace")
        who = "signed out"
        with contextlib.suppress(NotSignedIn):
            who = f"member {kit.current(request).member.id}"
        log.warning("Session page (%s, %s): %s", who,
                    request.headers.get("user-agent", "")[:80], " ".join(body.split()))  # fmt: skip
        return Response(status_code=204)

    @router.post("/session/ticket")
    async def fresh_ticket(request: Request) -> JSONResponse:
        """A new one-time ticket, so the page can reload itself without a cookie."""
        signed, _ = await kit.checked(request)
        ticket = kit.auth.create_link_token(signed.member)
        return JSONResponse({"ticket": ticket}, headers={"Cache-Control": "no-store"})

    @router.get("/session/state")
    def session_state(request: Request) -> JSONResponse:
        signed = kit.current(request)
        state = current_state(signed, seen=True)
        return JSONResponse(state, headers={"Cache-Control": "no-store"})

    # ----- CK1: the cook screen ---------------------------------------------------------------

    @router.get("/session/cook/view", response_class=HTMLResponse)
    async def cook_view(request: Request) -> Response:
        """The cook screen's regions, drawn again when its state changes."""
        signed = kit.current(request)
        if cooking() is not None:
            await cooking().prepare(signed.member)
        state = current_state(signed)
        if state.get("kind") != "cooking":
            return Response(status_code=204)
        return page(request, "cook/_view.html", member=signed.member, csrf=signed.csrf_token,
                    state=state)  # fmt: skip

    @router.post("/session/cook/chat")
    async def cook_chat(request: Request) -> Response:
        """CK5: Ask Themi on the cook screen, as their own chat with Themi (answers show in
        the drawer and in Telegram)."""
        signed, form = await kit.checked(request)
        member = app.store.get_member(signed.member.id)
        event = cooking().page_chat_event(member, str(form.get("text", ""))) if cooking() else None
        handler = getattr(app.channel, "handler", None)
        if event is not None and handler is not None:
            await handler.handle(event, app.channel)
        if request.headers.get("X-Requested-With") == "fetch":
            return JSONResponse(current_state(signed), headers={"Cache-Control": "no-store"})
        return kit.redirect("/session")

    @router.post("/session/cook/prefs")
    async def cook_prefs(request: Request) -> Response:
        """CK7: A- and A+ (and the theme and steps view) from the cook screen, kept as their
        preferences, as Settings keeps them."""
        from themi_home.cooking import CookingPreferences

        return await keep_look(request, CookingPreferences, "cooking", ("theme", "steps_view"))

    async def keep_look(
        request: Request, model: type[Preferences], prefix: str, fields: tuple[str, ...]
    ) -> Response:
        """A-, A+ and the look from a session screen's menu, kept in that screen's settings."""
        signed, form = await kit.checked(request)
        member = app.store.get_member(signed.member.id)
        changes: dict[str, Any] = {}
        size = str(form.get("text_size", ""))
        if size in ("up", "down"):
            now = getattr(app.store.preferences(member.id, model), f"{prefix}_text_size")
            changes[f"{prefix}_text_size"] = next_size(now, size)
        for field in fields:
            if form.get(field):
                changes[f"{prefix}_{field}"] = str(form[field])
        try:
            app.store.save_preferences(member, member.id, model, **changes)
        except InvalidValue:
            return Response(status_code=400)
        return JSONResponse(current_state(signed), headers={"Cache-Control": "no-store"})

    # ----- BD6a: the body double's page, on the same shell -------------------------------------

    @router.get("/session/view", response_class=HTMLResponse)
    def session_view(request: Request) -> Response:
        """The body double page's regions, drawn again when its state changes."""
        signed = kit.current(request)
        state = current_state(signed)
        if not state.get("active") or state.get("kind") == "cooking":
            return Response(status_code=204)
        return page(request, "session/_view.html", member=signed.member, csrf=signed.csrf_token,
                    state=state)  # fmt: skip

    @router.post("/session/prefs")
    async def session_prefs(request: Request) -> Response:
        from themi_home.body_double import BodyDoublePreferences

        return await keep_look(request, BodyDoublePreferences, "body_double", ("theme",))

    @router.post("/session/cook/{session_id:int}/say")
    async def cook_say(request: Request, session_id: int) -> Response:
        """CK8: one phrase from the cook screen's mic, as a typed line would go (RC3's
        handlers), else to Ask Themi. Only once they've turned voice on in Settings.
        AP6: or `audio`, a clip of it, from a browser that can't recognise speech."""
        signed, form = await kit.checked(request)
        from themi_home import cooking_screen, cooking_voice
        from themi_home.cooking import CookingPreferences

        found = cooking().get(session_id) if cooking() is not None else None
        member = app.store.get_member(signed.member.id)
        if found is None or found.ended_at is not None or not cooking_screen.may_tap(found, member):
            return Response(status_code=404)
        if not app.store.preferences(member.id, CookingPreferences).cooking_voice:
            return Response(status_code=403)  # off until each person turns it on
        words, clip = str(form.get("text", "")), form.get("audio")
        if clip is not None and not isinstance(clip, str):
            words = await cooking_voice.written_out(
                app.services, member, await clip.read(), clip.content_type or ""
            )
            if not words:
                state = {**current_state(signed), "heard": "", "said": cooking_voice.MISSED}
                return JSONResponse(state, headers={"Cache-Control": "no-store"})
        heard = await cooking_voice.say(cooking(), member, found, words)
        if heard.ask:
            event = cooking().page_chat_event(member, heard.words)
            handler = getattr(app.channel, "handler", None)
            if event is not None and handler is not None:
                await handler.handle(event, app.channel)
        await cooking().prepare(member)
        state = {**current_state(signed), "heard": heard.words, "said": heard.said,
                 "open_chat": heard.ask}  # fmt: skip
        return JSONResponse(state, headers={"Cache-Control": "no-store"})

    @router.post("/session/cook/mix")
    async def cook_mix(request: Request) -> Response:
        """CK15b: a mix made for the recipe, for the kind the cook screen plays: the kept one,
        or (`fresh`) a new one. `{"mix": null}` when there's none to be had; the built-in
        tracks play then."""
        signed, form = await kit.checked(request)
        if cooking() is None:
            return Response(status_code=404)
        member = app.store.get_member(signed.member.id)
        kind, fresh = str(form.get("kind", "")), form.get("fresh") == "1"
        made = await cooking().mix(member, kind, fresh=fresh)
        return JSONResponse({"mix": made}, headers={"Cache-Control": "no-store"})

    @router.post("/session/cook/chime")
    async def cook_chime(request: Request) -> Response:
        """CK3: the chime's volume on the cook screen, kept for next time."""
        signed, form = await kit.checked(request)
        from themi_home.cooking import CookingPreferences

        try:
            volume = int(str(form.get("volume", "")))
            app.store.save_preferences(signed.member, signed.member.id, CookingPreferences,
                                       cooking_chime_volume=volume)  # fmt: skip
        except (ValueError, InvalidValue):
            return Response(status_code=400)
        return Response(status_code=204)

    @router.post("/session/cook/{session_id:int}/act")
    async def cook_act(request: Request, session_id: int) -> Response:
        signed, form = await kit.checked(request)
        found = cooking().get(session_id) if cooking() is not None else None
        if found is None or (found.member_id != signed.member.id and not found.in_group):
            return Response(status_code=404)  # someone else's session is no business of theirs
        try:
            seq = int(str(form.get("seq", "")))
        except ValueError:
            seq = -1
        member = app.store.get_member(signed.member.id)
        action = str(form.get("action", ""))
        tapped = await cooking().act_from_page(member, session_id, action, seq, dict(form))
        asked = action == "out_swap" and tapped.ok  # CK6: the swap is a question in the drawer
        if asked:
            event = cooking().page_chat_event(member, tapped.said)
            handler = getattr(app.channel, "handler", None)
            if event is not None and handler is not None:
                await handler.handle(event, app.channel)
        if request.headers.get("X-Requested-With") == "fetch":
            await cooking().prepare(member)
            state = {**current_state(signed), "said": "" if asked else tapped.said,
                     "open_chat": asked}  # fmt: skip
            return JSONResponse(state, headers={"Cache-Control": "no-store"})
        return kit.redirect("/session")

    @router.post("/session/music")
    async def session_music(request: Request) -> Response:
        """BD5a: their loop and volume, kept for next time."""
        signed, form = await kit.checked(request)
        from themi_home.body_double_music import set_sound

        sound = str(form.get("sound", "")) or None
        try:
            volume = int(str(form["volume"])) if form.get("volume") not in (None, "") else None
            set_sound(app.store, signed.member, sound, volume)
        except (ValueError, InvalidValue):
            return Response(status_code=400)
        bd = body_double()
        if form.get("played") and bd is not None:  # BD5b: it played in this session
            from themi_home.body_double import BodyDoublePreferences
            from themi_home.body_double_music import LOOPS

            member = app.store.get_member(signed.member.id)
            loop = LOOPS[app.store.preferences(member.id, BodyDoublePreferences).body_double_sound]
            bd.note_music(member, f"builtin:{loop.key}", loop.name)
        return Response(status_code=204)

    @router.post("/session/spotify")
    async def session_spotify(request: Request) -> Response:
        """F34i: one of their playlists on their active device, or Pause, or Next."""
        signed, form = await kit.checked(request)
        from themi_home.music import CATEGORY, NEXT, PAUSE, PLAY, SHUFFLE, set_shuffle

        bd = body_double()
        session = bd.current(signed.member) if bd is not None else None
        cooking_state = (
            current_state(signed) if session is None and cooking() is not None else {}
        )  # CK5: Spotify on the cook screen too
        if app.services.maybe(keys.music) is None or (
            session is None and cooking_state.get("kind") != "cooking"
        ):
            return kit.redirect("/session")
        action = str(form.get("action", ""))
        if "shuffle" in form and action in ("play", "shuffle"):  # F47a: the toggle, kept
            set_shuffle(app.store, signed.member, form.get("shuffle") == "on")
        if action == "play":
            playlists = (
                bd.state(signed.member).get("spotify", []) if bd is not None and session is not None
                else (cooking_state.get("music") or {}).get("spotify", [])
            )  # fmt: skip
            kept = {p["uri"]: p for p in playlists}
            chosen = kept.get(str(form.get("uri", "")))
            if chosen is None:  # only their own, as read for this session
                return Response(status_code=400)
            summary, payload, executor = (
                f"Play {chosen['name']} on Spotify",
                {"uri": chosen["uri"], "name": chosen["name"], "count": chosen.get("count", 0),
                 "from_phone": PHONE.search(request.headers.get("User-Agent", "")) is not None},
                PLAY,
            )  # fmt: skip
        elif action == "shuffle":
            on = form.get("shuffle") == "on"
            summary, payload, executor = (
                "Shuffle Spotify" if on else "Spotify in order",
                {"on": on},
                SHUFFLE,
            )
        elif action in ("pause", "next"):
            summary = "Pause Spotify" if action == "pause" else "Next on Spotify"
            payload, executor = {}, PAUSE if action == "pause" else NEXT
        else:
            return Response(status_code=400)
        outcome = await app.services.autonomy.stage(
            CATEGORY, signed.member, summary, payload, executor, interactive=True,
            requested=True,
        )  # fmt: skip
        if request.headers.get("X-Requested-With") == "fetch":  # what Spotify said, on the page
            state = {**current_state(signed), "said": outcome.message}
            return JSONResponse(state, headers={"Cache-Control": "no-store"})
        return kit.redirect("/session")

    @router.post("/session/chat")
    async def session_chat(request: Request) -> Response:
        """BD3b: chat on the page during a sprint's break, as their own chat with Themi."""
        signed, form = await kit.checked(request)
        bd = body_double()
        event = bd.page_chat_event(signed.member, str(form.get("text", ""))) if bd else None
        handler = getattr(app.channel, "handler", None)
        if event is not None and handler is not None:
            await handler.handle(event, app.channel)
        if request.headers.get("X-Requested-With") == "fetch":
            return session_state(request)
        return kit.redirect("/session")

    @router.get("/session/pictures/{session_id:int}/{index:int}")
    def step_picture(request: Request, session_id: int, index: int) -> Response:
        """BD4b: a step's picture, only ever to the session's owner."""
        signed = kit.current(request)
        bd = body_double()
        pictures = getattr(bd, "pictures", None)
        found = bd.get(session_id) if bd is not None else None
        if pictures is None or found is None or found.member_id != signed.member.id:
            return Response(status_code=404)
        row = pictures.row(session_id, index)
        path = pictures.path(row) if row is not None else None
        if row is None or path is None:
            return Response(status_code=404)
        return FileResponse(path, media_type=row["mime_type"] or "image/png",
                            headers={"Cache-Control": "private, max-age=3600"})  # fmt: skip

    @router.post("/session/pictures/redo")
    async def redo_picture(request: Request) -> Response:
        signed, form = await kit.checked(request)
        pictures = getattr(body_double(), "pictures", None)
        if pictures is not None:
            try:
                step = int(str(form.get("step", "0")) or 0)
                pictures.redo(signed.member, step, str(form.get("words", "")))
            except ValueError:
                pass
        if request.headers.get("X-Requested-With") == "fetch":
            return session_state(request)
        return kit.redirect("/session")

    @router.post("/session/{session_id:int}/act")
    async def session_act(request: Request, session_id: int) -> Response:
        signed, form = await kit.checked(request)
        bd = body_double()
        found = bd.get(session_id) if bd is not None else None
        if bd is None or found is None or found.member_id != signed.member.id:
            return Response(status_code=404)  # someone else's session is no business of theirs
        try:
            seq = int(str(form.get("seq", "")))
        except ValueError:
            seq = -1
        action, mode = str(form.get("action", "")), str(form.get("mode", ""))
        tapped = await bd.act_from_page(signed.member, session_id, action, seq, mode)
        if request.headers.get("X-Requested-With") == "fetch":
            state = current_state(signed, seen=True)
            if tapped and action == "switch" and state.get("mode") not in (None, mode):
                from themi_home.body_double_guided import NO_PROPOSAL_TEXT

                state["said"] = NO_PROPOSAL_TEXT  # BD6a: no steps to show, so it's quiet
            return JSONResponse(state, headers={"Cache-Control": "no-store"})
        return kit.redirect("/session")

    return router
