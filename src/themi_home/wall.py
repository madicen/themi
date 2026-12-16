"""The wall (WL1): a page for the Cozyla frame, signed in as the household.

In the home pack, not the core: the core's standard modules never name the wall (CR21b).

The Themi Wall Plan is the design. This prompt is the module and the frame's sign-in:

- An admin presses Pair a frame on `/wall/frames` and gets a 6-digit code, good for 10
  minutes and once. The frame opens `/wall/pair` and types it, and gets its own cookie.
- A frame belongs to the household, not a person. Its cookie (`themi_wall`) is not a
  website session, so every other page answers it as signed out; it reaches only the wall.
- It doesn't run out with use. The admin page lists frames with when each was last seen,
  and Revoke signs one out at its next request.
- Five wrong codes in ten minutes stop pairing for ten minutes.
- The frame's token and the pairing code are kept only as hashes, never logged.
- A member's own session can open `/wall` too, for a look from a phone.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import logging
import re
import secrets
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
)

from themi import clock
from themi.accounts import Member
from themi.autonomy import ExecutionContext
from themi.channels.kinds import MessageKind
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.modules import Module, ModuleContext
from themi.modules.groups import YOUR_DAY
from themi.modules.web import MenuEntry
from themi.standard.lists import THINGS_TO_BUY
from themi.storage.db import Database
from themi.web import icons
from themi_home import keys, wall_focus, wall_talk
from themi_home.wall_alerts import (
    ANSWERS,
    CANCEL,
    SKIP_STOP,
    answer_alert,
    answer_parcel,
    cancel_timer,
)
from themi_home.wall_calendars import WallCalendars
from themi_home.wall_columns import TONES, BadLayout, WallColumns, moved
from themi_home.wall_lists import GROCERIES, OfferedList, WallLists
from themi_home.wall_view import (
    COOKING,
    STRIP_FROM,
    THEME_COLOR,
    WallColumn,
    WallItem,
    WallScreen,
    WallSettings,
    WallView,
    is_for_both,
)
from themi_home.wall_views import (
    WallViews,
    calendar_view,
    dish_view,
    dishes_view,
    list_view,
    note_view,
    recipe_named,
)

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi.web.kit import Kit

NAME = "wall"
CODE_TTL = timedelta(minutes=10)
MISSES_ALLOWED = 5
LOCKED_FOR = timedelta(minutes=10)
log = logging.getLogger(__name__)
WALL_COOKIE = "themi_wall"
COOKIE_AGE = timedelta(days=400)  # the longest a browser keeps a cookie
DEFAULT_NAME = "Wall"
# refreshed on their own (WA2: and the alerts)
PARTS = ("top", "note", "baby", "today", "columns", "week", "smalls", "night", "alerts", "away")
TAP = "wall_tap"  # WL4: the category and executor of a tick on the wall
WHERE = "on the wall"  # as praise says it ("Ticked off on the wall: ...")
CLOSE_AFTER = 120  # WL5a: seconds without a touch before a view closes itself
LATER_TONIGHT = 21  # WL5b: "Later tonight" brings the note back at 9 pm
QUIET_ALERT_HOURS = 12  # an alert's "Got it": quiet for the rest of it, or this long
OP_WORDS = {"tomorrow": "tomorrow", "nextweek": "next week", "family": "a family to-do"}


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class WallDevice:
    id: int
    name: str
    csrf_token: str
    paired_at: datetime
    last_seen_at: datetime
    display: str | None = None
    layout: str | None = None  # WL10: None follows the screen


# F52a: how a frame's page says it's shown (the Themi-Wall-Display header), and what Wall
# frames says about it.
DISPLAY_HEADER = "Themi-Wall-Display"
DISPLAYS = {
    "fullscreen": "Full screen app",
    "fullscreen-api": "Full screen from its button",  # F74a
    "standalone": "In its own window, with Android's bars",
    "browser": "In a Chrome tab: see the guide",
}

# WL12: the phone's tabs, in the tab bar's order
PHONE_TABS = ("today", "lists", "people")

# WL10: each frame's Layout. None (no row value) follows the screen's shape.
LAYOUTS = {
    "": "Follow the screen",
    "portrait": "Always portrait",
    "landscape": "Always landscape",
}


class WallDevices:
    """The household's paired frames and the codes that pair them."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ----- pairing ---------------------------------------------------------------------

    def new_code(self, admin: Member) -> str:
        """A fresh 6-digit code; any earlier code still open stops working."""
        now = clock.now()
        code = f"{secrets.randbelow(10**6):06d}"
        with self.db.transaction():
            self.db.execute(
                "UPDATE wall_pairing_codes SET used_at = ? WHERE used_at IS NULL",
                (to_utc_iso(now),),
            )
            self.db.execute(
                "INSERT OR REPLACE INTO wall_pairing_codes "
                "(code_hash, created_by, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (_hash(code), admin.id, to_utc_iso(now), to_utc_iso(now + CODE_TTL)),
            )
        return code

    def locked(self) -> bool:
        since = to_utc_iso(clock.now() - LOCKED_FOR)
        misses = self.db.scalar("SELECT COUNT(*) FROM wall_pairing_misses WHERE at > ?", (since,))
        return int(misses or 0) >= MISSES_ALLOWED

    def pair(self, code: str, name: str = "") -> str | None:
        """The new frame's token, or None for a wrong, used or expired code (or while
        pairing is locked)."""
        if self.locked():
            return None
        now = clock.now()
        cleaned = "".join(ch for ch in code if ch.isdigit())
        with self.db.transaction():
            row = self.db.one(
                "SELECT code_hash, created_by, expires_at FROM wall_pairing_codes "
                "WHERE code_hash = ? AND used_at IS NULL",
                (_hash(cleaned),),
            )
            if row is None or datetime.fromisoformat(row["expires_at"]) <= now:
                self.db.execute(
                    "INSERT INTO wall_pairing_misses (at) VALUES (?)", (to_utc_iso(now),)
                )
                return None
            self.db.execute(
                "UPDATE wall_pairing_codes SET used_at = ? WHERE code_hash = ?",
                (to_utc_iso(now), row["code_hash"]),
            )
            self.db.execute("DELETE FROM wall_pairing_misses")
            token = secrets.token_urlsafe(32)
            self.db.execute(
                "INSERT INTO wall_devices (name, token_hash, csrf_token, paired_by, paired_at, "
                "last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    name.strip()[:60] or DEFAULT_NAME,
                    _hash(token),
                    secrets.token_urlsafe(24),
                    row["created_by"],
                    to_utc_iso(now),
                    to_utc_iso(now),
                ),
            )
        return token

    # ----- frames ------------------------------------------------------------------------

    def device(self, token: str | None, display: str | None = None) -> WallDevice | None:
        """The frame this cookie belongs to, marked as seen now; None when it's unknown or
        revoked. A known `display` (F52a) is kept with it; anything else leaves it be."""
        if not token:
            return None
        row = self.db.one(
            "SELECT * FROM wall_devices WHERE token_hash = ? AND revoked_at IS NULL",
            (_hash(token),),
        )
        if row is None:
            return None
        now = clock.now()
        shown = display if display in DISPLAYS else row["display"]
        self.db.execute(
            "UPDATE wall_devices SET last_seen_at = ?, display = ? WHERE id = ?",
            (to_utc_iso(now), shown, row["id"]),
        )
        return _device({**row, "last_seen_at": to_utc_iso(now), "display": shown})

    def all(self) -> list[WallDevice]:
        rows = self.db.query(
            "SELECT * FROM wall_devices WHERE revoked_at IS NULL ORDER BY paired_at"
        )
        return [_device(row) for row in rows]

    def set_layout(self, device_id: int, layout: str) -> bool:
        """WL10: hold a frame to `layout` ("portrait", "landscape"), or "" to follow the
        screen. False for an unknown layout or a frame that's gone."""
        if layout not in LAYOUTS:
            return False
        return (
            self.db.update(
                "UPDATE wall_devices SET layout = ? WHERE id = ? AND revoked_at IS NULL",
                (layout or None, device_id),
            )
            > 0
        )

    def revoke(self, device_id: int) -> bool:
        return (
            self.db.update(
                "UPDATE wall_devices SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                (to_utc_iso(clock.now()), device_id),
            )
            > 0
        )

    @staticmethod
    def csrf_ok(device: WallDevice, submitted: str | None) -> bool:
        return bool(submitted) and hmac.compare_digest(device.csrf_token, submitted or "")


def _device(row: dict) -> WallDevice:
    return WallDevice(
        row["id"],
        row["name"],
        row["csrf_token"],
        datetime.fromisoformat(row["paired_at"]),
        datetime.fromisoformat(row["last_seen_at"]),
        row["display"],
        row["layout"],
    )


# ----- WL4: ticking things off ------------------------------------------------------------


class WallTaps:
    """A tap's change, run by the trust tiers (`wall_tap`, automatic: the person's own
    decision), as the person it was for. Payload: the item's key, who, and ticked or not."""

    def __init__(self, services: Services) -> None:
        self.services = services

    async def execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        by = self.services.store.get_member(int(payload["by"]))
        if "op" in payload:  # WL5b: a change made in a List view
            return await self._change(payload, by)
        key, done = str(payload["key"]), bool(payload["done"])
        kind, _, rest = key.partition("-")
        if kind == "task":
            board = self.services.get(keys.taskboard)
            if done:
                return await board.complete(int(rest), by, ticked_on=WHERE)
            task = await board.reopen(int(rest))
            return f"{task.title} is open again."
        if kind == "late":  # F65m: a last-chance chore, for the round that ended that day
            task_id, _, day = rest.partition("-")
            if not done:
                return "That round is done."
            board = self.services.get(keys.taskboard)
            return await board.complete(
                int(task_id), by, ticked_on=WHERE, for_day=date.fromisoformat(day)
            )
        if kind == "step":
            routines = self.services.get(keys.routines)
            item_id, _, day = rest.partition("-")
            item = routines.item(int(item_id))
            if item is None:
                return "That step isn't in the routine any more."
            if done:
                routines.tick(item, date.fromisoformat(day))
                return f"Ticked {item.title}."
            routines.untick(item, date.fromisoformat(day))
            return f"Unticked {item.title}."
        raise ValueError(f"not something on the wall: {key}")

    async def _change(self, payload: dict[str, Any], by: Member) -> str:
        """Tomorrow, Next week, Give to, Make it a family to-do, Change the words, Add, and
        (on the grocery list) Bought."""
        op, text = str(payload["op"]), str(payload.get("text", "")).strip()
        if op.startswith("list_"):
            return self._list_change(op, payload, by, text)
        if op == "bought":
            groceries = self.services.get(keys.groceries)
            groceries.finish(text, "bought")
            return f"{text} is off the grocery list."
        board = self.services.get(keys.taskboard)
        if op == "add":
            owner = payload.get("owner")
            doer = self.services.store.get_member(int(owner)) if owner else by
            task = await board.create(by, text, "errand", 1, assignee=doer)
            if not owner:  # the family list
                await board.reassign(task.id, None, shared=True)
            return f"Added {task.title}."
        task_id = int(payload["task"])
        today = clock.now().astimezone(self._tz()).date()
        if op == "tomorrow":
            return await board.reschedule(task_id, today + timedelta(days=1))
        if op == "nextweek":
            return await board.reschedule(task_id, today + timedelta(days=7))
        if op == "give":
            to = self.services.store.get_member(int(payload["to"]))
            task = await board.reassign(task_id, to)
            return f"{task.title} is {to.name}'s now."
        if op == "family":
            task = await board.reassign(task_id, None, shared=True)
            return f"{task.title} is on the family list now."
        if op == "words":
            task = await board.update(task_id, by, title=text)
            return f"It reads {task.title} now."
        if op == "edit":  # F65k (idea #276): its words and its day, from its page
            return await self._edit(board, task_id, by, payload, text)
        if op == "cancel":  # F64i: dropped on Delete (the record's kept)
            return await board.cancel(task_id, by)
        if op == "restore":  # F64i: its Undo
            task = await board.restore(task_id)
            return f"{task.title} is back."
        if op == "skip":  # F64i: a chore dropped on Delete, "just this time"
            return await board.skip_round(task_id, by)
        if op == "unskip":  # its Undo: the round back on the day it was
            return await board.reschedule(task_id, date.fromisoformat(str(payload["due"])))
        raise ValueError(f"not a change the wall makes: {op}")

    async def _edit(
        self, board: Any, task_id: int, by: Member, payload: dict[str, Any], text: str
    ) -> str:
        """F65k: a new title (when it differs), and a new day ("none": no date) and time
        ("none": no time); "" leaves either as it is."""
        from themi.standard.tasks import KEEP

        task = board.get(task_id)
        if text and text != task.title:
            task = await board.update(task_id, by, title=text)
        due, at = str(payload.get("due") or ""), str(payload.get("time") or "")
        if due or at:
            due_on = task.due_on if not due else None if due == "none" else date.fromisoformat(due)
            due_time: Any = KEEP if not at else None if at == "none" else time.fromisoformat(at)
            await board.reschedule(task_id, due_on, due_time=due_time)
        return f"Saved: {task.title}."

    def _list_change(self, op: str, payload: dict[str, Any], by: Member, text: str) -> str:
        """F59e: a household list's tick, put back or add, from its List view."""
        lists = self.services.get(keys.lists)
        nl = lists.get(int(payload["list"]), by)
        if nl is None:
            return "That list isn't there any more."
        if op == "list_add":
            added = lists.add(nl, [text], by)
            buying = self.services.maybe(keys.buying)
            if added and buying is not None and nl.purpose == THINGS_TO_BUY:
                buying.remember(text, kind="other")  # F80d: as buying's own add keeps it
            return f"Added {text} to {nl.name}." if added else f"{text} is on {nl.name} already."
        item = next((i for i in nl.items if i.id == int(payload["item"])), None)
        if item is None:
            return "That one isn't on the list any more."
        if op == "list_rename":  # F64g: Things to cook's Rename
            lists.rename_item(item, text)
            return f"It reads {text} now."
        if op == "list_remove":  # F64g: off the list, not made
            lists.remove(item)
            return f"Took {item.name} off {nl.name}."
        lists.tick(item, op == "list_tick", by)
        if op == "list_tick":
            return f"Ticked {item.name} off {nl.name}."
        return f"{item.name} is back on {nl.name}."

    def _tz(self) -> ZoneInfo:
        family = self.services.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")


# ----- the website ---------------------------------------------------------------------


def refreshed(response: Response) -> Response:
    """F66e, bug #293: a view's answer that changed a task tells the home screen's columns,
    note and smalls to reload (`wall-refresh`), so closing the view leaves nothing stale."""
    response.headers["HX-Trigger"] = "wall-refresh"
    return response


def _day(value: str) -> date:
    """A day from a view's address; today's date for nonsense (the view then shows nothing
    it shouldn't, since each looks the day up itself)."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        return clock.now().date()


def routes(kit: Kit) -> APIRouter:
    from themi.web.kit import NotSignedIn

    router = APIRouter()
    devices: WallDevices = kit.app.services.get(WallDevices)

    def frame(request: Request) -> WallDevice | None:
        return devices.device(request.cookies.get(WALL_COOKIE), request.headers.get(DISPLAY_HEADER))

    def pair_page(request: Request, status: int = 200, error: str = "") -> HTMLResponse:
        return kit.page(request, "wall/pair.html", status, error=error)

    def viewer(request: Request) -> str | None:
        """The CSRF token of whoever is looking (a paired frame, or a member signed in on
        their phone), or None when nobody is."""
        device = frame(request)
        if device is not None:
            return device.csrf_token
        try:
            return kit.current(request).csrf_token
        except NotSignedIn:
            return None

    def gone() -> Response:
        """A part asked for by a frame that's been signed out: back to pairing."""
        return Response(status_code=401, headers={"HX-Redirect": "/wall/pair"})

    @router.get("/wall", response_class=HTMLResponse)
    def wall(request: Request) -> Response:
        csrf = viewer(request)
        if csrf is None:
            return RedirectResponse("/wall/pair", status_code=303)
        screen = WallView(kit.app.services).screen()
        device = frame(request)  # WL10: a frame's Layout; a member's phone follows its screen
        tab, who = phone_tab(request, screen, device)
        return kit.page(
            request, "wall/home.html", screen=screen, csrf=csrf, theme_color=THEME_COLOR,
            layout=device.layout if device is not None else None, tab=tab, who=who,
        )  # fmt: skip

    def phone_tab(
        request: Request, screen: WallScreen, device: WallDevice | None
    ) -> tuple[str, WallColumn | None]:
        """WL12: the phone's tab from the address (`?tab=`), Today unless it names another,
        and on People whose page (`?who=` a member's id or "together"): the one asked for, else
        the signed-in member's own, else the first column. The frames ignore both."""
        tab = request.query_params.get("tab", "")
        tab = tab if tab in PHONE_TABS else "today"
        asked = request.query_params.get("who", "")
        mine = ""
        if device is None:
            with contextlib.suppress(NotSignedIn):
                mine = f"m{kit.current(request).member.id}"
        keys_ = {c.key: c for c in screen.columns}
        wanted = "together" if asked == "together" else f"m{asked}"
        first = screen.columns[0] if screen.columns else None
        who = keys_.get(wanted) or keys_.get(mine) or first
        return tab, who

    @router.get("/wall/part/{part}", response_class=HTMLResponse)
    def wall_part(request: Request, part: str) -> Response:
        """One part of the screen, for the page's poll (WL2)."""
        if part not in PARTS:
            return Response(status_code=404)
        if viewer(request) is None:
            return gone()
        screen = WallView(kit.app.services).screen()
        return kit.page(request, f"wall/_{part}.html", screen=screen)

    @router.get("/wall/alerts/mark")
    def alerts_mark(request: Request) -> Response:
        """F84: the kitchen's timers in a few letters, asked for every 3 seconds: the page
        asks for the alerts when it changes. The whole screen is too much to draw so often."""
        if viewer(request) is None:
            return Response(status_code=401)
        mark = WallView(kit.app.services).kitchen_mark()
        return Response(mark, media_type="text/plain", headers={"Cache-Control": "no-store"})

    async def posted(request: Request) -> dict[str, str] | None:
        """A POST's form after its CSRF check (the frame's token or a member's session's);
        None when nobody is looking any more."""
        csrf = viewer(request)
        if csrf is None:
            return None
        form = {k: str(v) for k, v in (await request.form()).items()}
        submitted = form.get("csrf") or request.headers.get("X-CSRF-Token") or ""
        if not submitted or not hmac.compare_digest(csrf, submitted):
            raise PermissionError("missing or wrong CSRF token")
        return form

    @router.post("/wall/sitter", response_class=HTMLResponse)
    async def sitter_tap(request: Request) -> Response:
        """VA9: the pet-sitter ticks (or unticks) an item on the away screen; nothing else
        can be changed from it. Answers with the away screen."""
        form = await posted(request)
        if form is None:
            return gone()
        trips = kit.app.services.maybe(keys.trips)
        if trips is not None:
            trips.sitter_tap(form.get("item", ""))
        screen = WallView(kit.app.services).screen()
        return kit.page(request, "wall/_away.html", screen=screen)

    @router.post("/wall/baby", response_class=HTMLResponse)
    async def baby_tap(request: Request) -> Response:
        """KB7: a button on the baby card logs it now (as whoever's signed in on a phone; on
        a frame at night, as the parent on shift). Answers with the columns, or at night with
        the night screen (`part=night`), on the phone's Today tab with the card (`part=baby`).
        F91: `ask` (a kind) shows its question first, `back` puts the buttons back, `undo`
        takes the last log back."""
        form = await posted(request)
        if form is None:
            return gone()
        child = form.get("child", "")
        asking = (int(child) if child.isdigit() else 0, form.get("ask", ""))
        baby_wall = kit.app.services.maybe(keys.baby_wall)
        if baby_wall is not None and not asking[1] and not form.get("back"):
            by = None
            with contextlib.suppress(NotSignedIn):
                by = kit.current(request).member
            baby_wall.tap(form, by)
        screen = WallView(kit.app.services).screen(ask_baby=asking)
        part = form.get("part", "")
        part = part if part in ("night", "baby") else "columns"
        return kit.page(request, f"wall/_{part}.html", screen=screen)

    @router.post("/wall/helped", response_class=HTMLResponse)
    async def helped(request: Request) -> Response:
        """KL4: a long press on a done Together chore: her picture on it for the day, or off
        again. Answers with the columns."""
        form = await posted(request)
        if form is None:
            return gone()
        tiles = kit.app.services.maybe(keys.together_tiles)
        key = form.get("key", "")
        if tiles is not None and key.startswith("task-") and key[5:].isdigit():
            tiles.press(int(key[5:]))
        return kit.page(request, "wall/_columns.html", screen=WallView(kit.app.services).screen())

    @router.post("/wall/little", response_class=HTMLResponse)
    async def little_tap(request: Request) -> Response:
        """KL3: a touch on a picture tile dims it (ticks the step) or lights it again.
        Answers with the columns; no sound, no message, nothing at the end."""
        form = await posted(request)
        if form is None:
            return gone()
        pictures = kit.app.services.maybe(keys.little_routines)
        if pictures is not None and form.get("item", "").isdigit():
            pictures.tap(int(form["item"]))
        return kit.page(request, "wall/_columns.html", screen=WallView(kit.app.services).screen())

    @router.get("/wall/little/picture/{item_id:int}")
    def little_picture(request: Request, item_id: int) -> Response:
        """KL3: a step's photo, for the wall, only while its tile is showing."""
        if viewer(request) is None:
            return gone()
        pictures = kit.app.services.maybe(keys.little_routines)
        found = pictures.picture(item_id) if pictures is not None else None
        if pictures is None or found is None or not pictures.tile_showing(item_id):
            return Response(status_code=404)
        mime, data = found
        return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})

    @router.post("/wall/tap", response_class=HTMLResponse)
    async def tap(request: Request) -> Response:
        """WL4: tick or untick something showing on the wall. A Together item asks who did
        it first. Answers with the columns, already changed; a tap in a Person view (WL5a,
        `view=person/<id>`, with its unfolded routine as `open`) or the Together view (WL9d,
        `view=together`) answers with that view and has the columns refresh."""
        form = await posted(request)
        if form is None:
            return gone()
        view = WallView(kit.app.services)
        key = form.get("key", "")
        whose = form.get("view", "").removeprefix("person/")
        if whose.isdigit():
            item = WallViews(view).find(int(whose), key)
            by = next((m for m in view.people() if m.id == int(whose)), None)
            if item is not None and item.tappable and by is not None:
                await stage(by, key, item)
            opened = form.get("open", "")
            response = person_view(
                request, view, int(whose), int(opened) if opened.isdigit() else 0
            )
            response.headers["HX-Trigger"] = "wall-refresh"
            return response
        if whose == "together":
            return await together_tap(request, view, form)
        found = view.find(key) if not form.get("cancel") else None
        if found is None or not found[1].tappable:
            return columns(request, view)
        column, item = found
        people = {m.id: m for m in view.people()}
        if column.child:  # KS2: her tick closes the round as her, with the `tick` grant
            school = kit.app.services.maybe(keys.school_jobs)
            if key.startswith("trip-") and school is not None and school.trips is not None:
                trip = school.trips.get(int(key.removeprefix("trip-") or 0))
                if trip is not None and trip.child_id == column.member_id:
                    school.trips.here(trip.id)  # KT5: her "I'm here", nothing more
                return columns(request, view)
            if (
                column.member_id is not None
                and school is not None
                and school.may_tick(column.member_id)
            ):
                await stage(kit.app.store.get_member(column.member_id), key, item)
            return columns(request, view)
        if column.member_id is not None:
            by = people.get(column.member_id)
        elif item.done:  # unticking a shared one: whoever ticked it doesn't matter
            by = next(iter(people.values()), None)
        else:
            raw = form.get("by", "")
            by = people.get(int(raw)) if raw.isdigit() else None
            if by is None:
                return columns(request, view, ask=key)
        if by is not None:
            await stage(by, key, item)
        return columns(request, view)

    async def together_tap(request: Request, view: WallView, form: dict[str, str]) -> Response:
        """WL9d: a tap on the Together page. An open one asks who did it (as the column does);
        a done one is unticked."""
        key = form.get("key", "")
        item = WallViews(view).find_together(key) if not form.get("cancel") else None
        people = {m.id: m for m in view.people()}
        asking = ""
        if item is not None and item.tappable:
            raw = form.get("by", "")
            by = (
                next(iter(people.values()), None)
                if item.done
                else people.get(int(raw))
                if raw.isdigit()
                else None
            )
            if by is None and not item.done:
                asking = key
            elif by is not None:
                await stage(by, key, item)
        response = together_page(request, view, asking)
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    def together_page(
        request: Request, view: WallView, asking: str = "", **shown: Any
    ) -> HTMLResponse:
        found = WallViews(view).together(asking)
        return sheet(request, "_view_together.html", view=found, **shown)

    async def take_off(by: Member, task: Any, op: str) -> tuple[Any, dict[str, str] | None] | None:
        """F64i, F65j, F70f: a held task dropped on Delete ("delete", "stop": cancelled, its
        record kept) or a repeating one's "Just this time" ("skip"), staged as a tap, with its
        Undo once done. None for any other op. A repeating chore's plain "delete" is asked
        first by the caller."""
        payload: dict[str, Any] = {"by": by.id, "task": task.id}
        if op in ("delete", "stop"):
            payload["op"] = "cancel"
            summary = f"Delete {task.title} {WHERE}"
            undo = {"op": "undo_delete", "task": str(task.id), "label": f"{task.title} deleted."}
        elif op == "skip" and task.repeats:  # "N times a week" has no rounds: tomorrow, then
            payload["op"] = "skip" if task.repeat is not None else "tomorrow"
            summary = f"Skip {task.title} this time {WHERE}"
            due = task.due_on.isoformat() if task.due_on else ""
            undo = {"op": "undo_skip", "task": str(task.id), "due": due,
                    "label": f"{task.title} skipped this time."}  # fmt: skip
        else:
            return None
        outcome = await kit.app.services.autonomy.stage(TAP, by, summary, payload, TAP,
                                                        requested=True)  # fmt: skip
        return outcome, (undo if outcome.action.status == "done" else None)

    async def put_back(by: Member, task: Any, op: str, form: dict[str, str]) -> Any:
        """The Undo of `take_off`: "undo_delete" restores it, "undo_skip" puts the round back
        on its day."""
        payload: dict[str, Any] = {"by": by.id, "op": "restore", "task": task.id}
        if op == "undo_skip":
            payload.update(op="unskip", due=form.get("due", ""))
        return await kit.app.services.autonomy.stage(
            TAP, by, f"Undo for {task.title} {WHERE}", payload, TAP, requested=True
        )

    @router.post("/wall/view/together/move", response_class=HTMLResponse)
    async def together_move(request: Request) -> Response:
        """F65j (bug #275): F64i's press and hold on the Together page: dropped in its card
        (the family's order), on a person (theirs now, not shared), or on Delete (cancelled,
        its record kept; a repeating chore asks first), with Undo."""
        form = await posted(request)
        if form is None:
            return gone()
        view = WallView(kit.app.services)
        people = {m.id: m for m in view.people()}
        if not people:
            return HTMLResponse("")
        found = WallViews(view).together()
        board = kit.app.services.get(keys.taskboard)
        op, raw = form.get("op", ""), form.get("task", "")
        cards = {"either": found.either, "family": found.family}
        here = {
            name: [int(i.key[5:]) for i in sec.items if i.key.startswith("task-") and not i.done]
            for name, sec in cards.items()
        }
        task_id = int(raw) if raw.isdigit() else 0
        card = next((name for name, ids in here.items() if task_id in ids), None)
        if op in ("edit", "undo_edit") and card is not None:  # F65k
            task = board.get(task_id)
            by = people.get(task.assignee or 0) or next(iter(people.values()))
            outcome, undo = await save_edit(view, by, form, task_id)
            response = together_page(request, view, said=outcome.message, undo=undo)
            response.headers["HX-Trigger"] = "wall-refresh"
            return response
        if op in ("undo_delete", "undo_skip") and task_id:
            task = board.get(task_id)
            if task is None or not is_for_both(task):
                return together_page(request, view)
            by = people.get(task.assignee or 0) or next(iter(people.values()))
            outcome = await put_back(by, task, op, form)
            return refreshed(together_page(request, view, said=outcome.message))
        if card is None:
            return together_page(request, view)
        task = board.get(task_id)
        by = people.get(task.assignee or 0) or next(iter(people.values()))
        if op == "move":
            ids = [i for i in here[card] if i != task_id]
            before = form.get("before", "")
            at = ids.index(int(before)) if before.isdigit() and int(before) in ids else len(ids)
            ids.insert(at, task_id)
            view.set_family_order(ids)
            return refreshed(together_page(request, view))
        to = form.get("to", "")
        undo: dict[str, str] | None = None
        if op == "give" and to.isdigit() and int(to) in people:
            payload = {"by": by.id, "task": task_id, "op": "give", "to": int(to)}
            summary = f"Give {task.title} to {people[int(to)].name} {WHERE}"
            outcome = await kit.app.services.autonomy.stage(TAP, by, summary, payload, TAP,
                                                            requested=True)  # fmt: skip
        elif op == "delete" and task.repeats:
            return together_page(request, view, asking_task=task_id, asking_title=task.title)
        elif (taken := await take_off(by, task, op)) is not None:
            outcome, undo = taken
        else:
            return together_page(request, view)
        response = together_page(request, view, said=outcome.message, undo=undo)
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    async def stage(by: Member, key: str, item: WallItem) -> None:
        summary = f"{'Untick' if item.done else 'Tick off'} {item.title} {WHERE}"
        payload = {"key": key, "by": by.id, "done": not item.done}
        await kit.app.services.autonomy.stage(TAP, by, summary, payload, TAP, requested=True)

    def columns(request: Request, view: WallView, ask: str = "", **shown: Any) -> HTMLResponse:
        """The home screen's columns; `shown` (F70f): `said`, `undo`, `asking_task` and
        `asking_title` for the bar under them."""
        return kit.page(request, "wall/_columns.html", screen=view.screen(ask), **shown)

    def column_places(view: WallView) -> dict[tuple[str, str], list[int]]:
        """F70f: where each open task is on the home screen's columns: (member id or "family",
        "chores" or "todos") -> its task ids, in their order."""
        out: dict[tuple[str, str], list[int]] = {}
        for c in view.columns():
            to = str(c.member_id) if c.member_id else "family"
            for sec in c.sections:
                if sec.kind:
                    out[(to, sec.kind)] = [
                        int(i.key[5:]) for i in sec.items
                        if i.key.startswith("task-") and i.tappable and not i.done
                    ]  # fmt: skip
        return out

    @router.post("/wall/columns/move", response_class=HTMLResponse)
    async def columns_move(request: Request) -> Response:
        """F70f (Michael, 1 Dec: "dragging items between lists and reordering on the main
        page, just like how the drilled in pages have it"): F64i's press and hold on the home
        screen's columns. `to` is a member id or "family", `before` the task it lands before
        ("" for the end), in the section of its kind. In its own column it's put in order; in
        another person's it's given to them (told, as from chat) at that place; in Together
        it's the family's at that place, and from Together to a person it's theirs alone.
        `op` "delete", "stop", "skip" and their Undos are the drilled-in pages'."""
        form = await posted(request)
        if form is None:
            return gone()
        view = WallView(kit.app.services)
        people = {m.id: m for m in view.people()}
        if not people:
            return HTMLResponse("")
        board = kit.app.services.get(keys.taskboard)
        op, raw = form.get("op", "move") or "move", form.get("task", "")
        task_id = int(raw) if raw.isdigit() else 0
        first = next(iter(people.values()))
        if op in ("undo_delete", "undo_skip") and task_id:
            task = board.get(task_id)
            if task is None:
                return columns(request, view)
            outcome = await put_back(people.get(task.assignee or 0) or first, task, op, form)
            return columns(request, WallView(kit.app.services), said=outcome.message)
        places = column_places(view)
        source = next((where for where, ids in places.items() if task_id in ids), None)
        if source is None:
            return columns(request, view)
        task = board.get(task_id)
        here, kind = source
        by = people[int(here)] if here != "family" else people.get(task.assignee or 0) or first
        if op in ("delete", "stop", "skip"):
            if op == "delete" and task.repeats:  # which kind of delete, asked first
                return columns(request, view, asking_task=task_id, asking_title=task.title)
            taken = await take_off(by, task, op)
            if taken is None:
                return columns(request, view)
            outcome, undo = taken
            return columns(request, WallView(kit.app.services), said=outcome.message, undo=undo)
        to = form.get("to", "")
        if op != "move" or not (to == "family" or (to.isdigit() and int(to) in people)):
            return columns(request, view)
        ids = [i for i in places.get((to, kind), []) if i != task_id]
        before = form.get("before", "")
        ids.insert(ids.index(int(before)) if before.isdigit() and int(before) in ids else len(ids),
                   task_id)  # fmt: skip
        said = ""
        if to != here:
            if to == "family":
                payload: dict[str, Any] = {"by": by.id, "task": task_id, "op": "family"}
                summary = f"{task.title}: make it a family to-do {WHERE}"
            else:
                payload = {"by": by.id, "task": task_id, "op": "give", "to": int(to)}
                summary = f"Give {task.title} to {people[int(to)].name} {WHERE}"
            outcome = await kit.app.services.autonomy.stage(TAP, by, summary, payload, TAP,
                                                            requested=True)  # fmt: skip
            said = outcome.message
            if outcome.action.status != "done":  # waiting on someone: nothing moved yet
                return columns(request, WallView(kit.app.services), said=said)
        if to == "family":
            view.set_family_order(ids)
        else:
            view.set_order(people[int(to)], ids)
        return columns(request, WallView(kit.app.services), said=said)

    @router.post("/wall/week/calendar", response_class=HTMLResponse)
    async def week_calendar(request: Request) -> Response:
        """F55f (idea #239): a calendar's chip turns it off in the week ahead, or on again.
        Answers with the week, already changed."""
        form = await posted(request)
        if form is None:
            return gone()
        view = WallView(kit.app.services)
        key = form.get("calendar", "")
        if key in {c.key for c in view.week_calendars()}:
            WallCalendars(kit.app.services.store.db).toggle(key)
            view = WallView(kit.app.services)
        return kit.page(request, "wall/_week.html", screen=view.screen())

    # ----- WL5a: the views -------------------------------------------------------------

    def sheet(request: Request, template: str, **values: Any) -> HTMLResponse:
        return kit.page(request, f"wall/{template}", close_after=CLOSE_AFTER, **values)

    def editing(view: WallView, task_id: int) -> dict[str, Any] | None:
        """F65k (idea #276): a task unfolded on a page to change its words and its day: what
        the editor shows, with its day chips."""
        board = kit.app.services.get(keys.taskboard)
        try:
            task = board.get(task_id)
        except Exception:
            return None
        if task.status not in ("open", "snoozed"):
            return None
        today = view.household_day()
        saturday = today + timedelta(days=(5 - today.weekday()) % 7 or 7)
        monday = today + timedelta(days=7 - today.weekday())
        tomorrow = today + timedelta(days=1)
        chips = [("Today", today.isoformat()), ("Tomorrow", tomorrow.isoformat()),
                 ("The weekend", saturday.isoformat()), ("Next week", monday.isoformat()),
                 ("No date", "none")]  # fmt: skip
        return {
            "key": f"task-{task.id}",
            "id": task.id,
            "title": task.title,
            "due": task.due_on.isoformat() if task.due_on else "none",
            "time": task.due_time.strftime("%H:%M") if task.due_time else "",
            "repeats": task.repeats,
            "chips": chips,
        }

    async def save_edit(view: WallView, by: Member, form: dict[str, str], task_id: int) -> Any:
        """F65k: the editor's Save, staged as the wall's taps are; its Undo puts back what
        was there."""
        board = kit.app.services.get(keys.taskboard)
        task = board.get(task_id)
        before = {
            "op": "undo_edit", "task": str(task_id), "title": task.title,
            "due": task.due_on.isoformat() if task.due_on else "none",
            "time": task.due_time.strftime("%H:%M") if task.due_time else "none",
        }  # fmt: skip
        is_undo = form.get("op") == "undo_edit"
        title = " ".join(form.get("title", "").split())[:200]
        due = form.get("pick", "") or form.get("due", "")  # "Pick a day" wins
        if due and due != "none":
            try:
                date.fromisoformat(due)
            except ValueError:
                due = ""
        at = form.get("time", "").strip()
        if at and at != "none":
            try:
                time.fromisoformat(at)
            except ValueError:
                at = ""
        if not at and task.due_time is not None:
            at = "none"  # the time box emptied
        payload = {"by": by.id, "op": "edit", "task": task_id, "text": title, "due": due,
                   "time": at}  # fmt: skip
        outcome = await kit.app.services.autonomy.stage(
            TAP, by, f"Change {task.title} {WHERE}", payload, TAP, requested=True
        )
        undo = None
        if outcome.action.status == "done" and not is_undo:
            undo = before | {"label": f"{title or task.title} saved."}
        return outcome, undo

    def person_view(
        request: Request, view: WallView, member_id: int, opened: int = 0, **shown: Any
    ) -> HTMLResponse:
        found = WallViews(view).person(member_id, opened)
        if found is None:
            return HTMLResponse("")
        others = [  # F64i: where a held item can go
            (m.id, m.name, view.tone_of(m)) for m in view.people() if m.id != member_id
        ]
        return sheet(request, "_view_person.html", person=found, others=others,
                     family_tone=view.together_tone(), **shown)  # fmt: skip

    @router.post("/wall/view/person/{member_id:int}/move", response_class=HTMLResponse)
    async def person_move(request: Request, member_id: int) -> Response:
        """F64i (idea #274): a chore or to-do held and dropped on their page: somewhere else
        in its card (their own order), on another person or Family (given to them), or on
        Delete (cancelled, its record kept; a repeating chore asks first). Undo for a few
        seconds after a delete."""
        form = await posted(request)
        if form is None:
            return gone()
        view = WallView(kit.app.services)
        people = {m.id: m for m in view.people()}
        member = people.get(member_id)
        found = WallViews(view).person(member_id) if member else None
        if member is None or found is None:
            return HTMLResponse("")
        board = kit.app.services.get(keys.taskboard)
        op, raw = form.get("op", ""), form.get("task", "")
        cards = {k: sec for k, sec in (("chores", found.chores), ("todos", found.todos)) if sec}
        here = {
            name: [int(i.key[5:]) for i in sec.items if i.key.startswith("task-") and not i.done]
            for name, sec in cards.items()
        }
        task_id = int(raw) if raw.isdigit() else 0
        card = next((name for name, ids in here.items() if task_id in ids), None)
        if op in ("edit", "undo_edit") and task_id in [i for ids in here.values() for i in ids]:
            outcome, undo = await save_edit(view, member, form, task_id)  # F65k
            return refreshed(person_view(request, view, member_id, said=outcome.message, undo=undo))
        if op in ("undo_delete", "undo_skip") and task_id:  # its Undo: no longer on the page
            task = board.get(task_id)
            if task is None or task.assignee != member_id:
                return person_view(request, view, member_id)
            outcome = await put_back(member, task, op, form)
            return refreshed(person_view(request, view, member_id, said=outcome.message))
        if card is None:
            return person_view(request, view, member_id)
        task = board.get(task_id)
        if op == "move":
            ids = [i for i in here[card] if i != task_id]
            before = form.get("before", "")
            at = ids.index(int(before)) if before.isdigit() and int(before) in ids else len(ids)
            ids.insert(at, task_id)
            view.set_order(member, ids)
            return refreshed(person_view(request, view, member_id))
        payload: dict[str, Any] = {"by": member_id, "task": task_id}
        undo: dict[str, str] | None = None
        to = form.get("to", "")
        if op == "give" and to.isdigit() and int(to) in people and int(to) != member_id:
            payload.update(op="give", to=int(to))
            summary = f"Give {task.title} to {people[int(to)].name} {WHERE}"
        elif op == "give" and to == "family":
            payload["op"] = "family"
            summary = f"{task.title}: make it a family to-do {WHERE}"
            view.to_family_end(task_id)  # F65j: at the end of the family's order
        elif op == "delete" and task.repeats:  # a chore: which kind of delete, asked in place
            return person_view(request, view, member_id, asking=task_id, asking_title=task.title)
        elif (taken := await take_off(member, task, op)) is not None:
            outcome, undo = taken
            return refreshed(person_view(request, view, member_id, said=outcome.message, undo=undo))
        else:
            return person_view(request, view, member_id)
        outcome = await kit.app.services.autonomy.stage(
            TAP, member, summary, payload, TAP, requested=True
        )
        return refreshed(person_view(request, view, member_id, said=outcome.message, undo=undo))

    @router.get("/wall/view/event", response_class=HTMLResponse)
    def event_view(
        request: Request, day: str = "", m: int = 0, c: str = "", e: str = ""
    ) -> Response:
        if viewer(request) is None:
            return gone()
        found = WallViews(WallView(kit.app.services)).event(_day(day), m, c, e)
        return sheet(request, "_view_event.html", event=found) if found else HTMLResponse("")

    @router.post("/wall/view/event/send", response_class=HTMLResponse)
    async def send_event(request: Request) -> Response:
        form = await posted(request)
        if form is None:
            return gone()
        views = WallViews(WallView(kit.app.services))
        query = request.query_params  # the event, as its view's address names it
        day = _day(query.get("day", ""))
        m = int(query["m"]) if query.get("m", "").isdigit() else 0
        found = views.event(day, m, query.get("c", ""), query.get("e", ""))
        to = next(
            (p for p, _ in (found.send_to if found else ()) if str(p) == form.get("to")), None
        )
        if found is None or to is None:
            return HTMLResponse("")
        sent = await views.send_event(found, day, kit.app.store.get_member(to))
        return sheet(request, "_view_event.html", event=replace(found, sent=sent))

    @router.get("/wall/view/day/{day}", response_class=HTMLResponse)
    def day_view(request: Request, day: str) -> Response:
        if viewer(request) is None:
            return gone()
        found = WallViews(WallView(kit.app.services)).day(_day(day))
        return sheet(request, "_view_day.html", view=found) if found else HTMLResponse("")

    @router.get("/wall/calendar", response_class=HTMLResponse)
    async def calendar_screen(request: Request, day: str = "", month: str = "") -> Response:
        """F59f (idea #258): the calendar on its own screen: `day` (ISO, "" for today) a
        day at a time, or `month` ("2026-11") as a month. 404 outside what it goes to."""
        if viewer(request) is None:
            return gone()
        found = await calendar_view(views(), day=day, month=month)
        if found is None:
            return HTMLResponse("", status_code=404)
        return sheet(request, "_view_calendar.html", view=found)

    @router.post("/wall/calendar/calendar", response_class=HTMLResponse)
    async def calendar_toggle(request: Request) -> Response:
        """F59f: a calendar's chip on the calendar screen, as in the week ahead (F55f)."""
        form = await posted(request)
        if form is None:
            return gone()
        day, month = form.get("day", ""), form.get("month", "")
        found = await calendar_view(views(), day=day, month=month)
        if found is None:
            return HTMLResponse("", status_code=404)
        if form.get("calendar", "") in {c.key for c in found.calendars}:
            WallCalendars(kit.app.services.store.db).toggle(form["calendar"])
            found = await calendar_view(views(), day=day, month=month)
        response = sheet(request, "_view_calendar.html", view=found)
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    # ----- F59g (idea #257): talk to Themi from the wall --------------------------------

    talking = wall_talk.Talking()
    answering: wall_talk.Answering = kit.app.services.get(wall_talk.Answering)

    def talk_sheet(
        request: Request, token: str, member_id: int | None = None, missed: bool = False
    ) -> Response:
        """The sheet: "Who's this?" until someone's chosen, then their exchange today."""
        view = WallView(kit.app.services)
        people = view.people()
        chosen = member_id if member_id is not None else talking.who(token)
        member = next((m for m in people if m.id == chosen), None)
        kids = her_talk()
        child = next((c for c in kids if c.id == chosen), None) if member is None else None
        if child is not None:  # KS3: her exchange today, held in memory only
            member = kit.app.store.get_member(child.id)
        if member is not None:
            talking.keep(token, member.id)
        if child is not None:
            found: tuple[wall_talk.TalkLine, ...] = tuple(
                wall_talk.TalkLine(line.mine, line.text) for line in school_talk().lines(child.id)
            )
        else:
            found = wall_talk.lines(kit.app.services, member, view.tz()) if member else ()
        working = member is not None and answering.busy(member.id)
        tones = {c.member_id: c.tone for c in view.columns() if c.child}
        privacy = kit.app.services.maybe(keys.tween_privacy)
        return sheet(
            request, "_view_talk.html", member=member, lines=found, missed=missed,
            working=working,
            her_privacy=child is not None and privacy is not None and privacy.is_tween(child.id),
            people=[(m.id, m.name, view.tone_of(m)) for m in people]
            + [(c.id, c.called, tones.get(c.id, "p0")) for c in kids],
        )  # fmt: skip

    def school_talk() -> Any:
        school = kit.app.services.maybe(keys.school_jobs)
        return school.talk if school is not None else None

    def her_talk() -> list[Any]:
        """KS3: the School age children who may talk at the wall."""
        talk = school_talk()
        return talk.talkers() if talk is not None else []

    def in_tween(child_id: int) -> bool:
        children = kit.app.services.maybe(keys.children)
        return children is not None and children.in_stage(child_id, "tween")

    def child_of(member: Member) -> Any:
        return next((c for c in her_talk() if c.id == member.id), None)

    async def hand_over(event: Any) -> None:
        handler = getattr(kit.app.channel, "handler", None)
        if event is not None and handler is not None:
            await handler.handle(event, kit.app.channel)

    def speaker(member_id: str) -> Member | None:
        people = {m.id: m for m in WallView(kit.app.services).people()}
        if not member_id.isdigit():
            return None
        if int(member_id) in people:
            return people[int(member_id)]
        child = next((c for c in her_talk() if c.id == int(member_id)), None)
        return kit.app.store.get_member(child.id) if child is not None else None

    async def hear(child: Any, audio: bytes, mime: str) -> str:
        """KS3: a child's clip, transcribed through a guardian's AI (she has none); the words
        go no further than her answer."""
        from themi.ai.settings import AITask

        if not audio or len(audio) > wall_talk.MAX_AUDIO:
            return ""
        guardians = kit.app.services.get(keys.children).guardians(child.id)
        if not guardians:
            return ""
        client = kit.app.services.router.client_for(guardians[0].id, AITask.TRANSCRIPTION)
        try:
            return (await client.transcribe(audio, mime)).text.strip()
        except Exception:  # nothing heard: the sheet says so
            return ""

    def privacy_sheet(request: Request, child: Any, said: str = "") -> Response:
        """KT1: her privacy page: who sees each kind she keeps, the two fixed rows, what's
        kept about her by kind, and every safety note sent."""
        from themi_home import tween

        privacy = kit.app.services.get(keys.tween_privacy)
        children = kit.app.services.get(keys.children)
        return sheet(
            request, "_view_privacy.html", child=child, choices=privacy.choices(child.id),
            scopes=tween.SCOPE_WORDS, fixed=tween.FIXED, safety_words=tween.SAFETY_WORDS,
            kept=[w for _, w in children.kept_about(child)],
            log=privacy.safety_log(child.id), tz=WallView(kit.app.services).tz(), said=said,
        )  # fmt: skip

    def tween_of(member_id: str) -> Any:
        privacy = kit.app.services.maybe(keys.tween_privacy)
        child = next((c for c in her_talk() if str(c.id) == member_id), None)
        if privacy is None or child is None or not privacy.is_tween(child.id):
            return None
        return child

    @router.get("/wall/privacy", response_class=HTMLResponse)
    def privacy_page(request: Request, member: str = "") -> Response:
        if viewer(request) is None:
            return gone()
        child = tween_of(member)
        if child is None:
            return HTMLResponse("", status_code=404)
        return privacy_sheet(request, child)

    @router.post("/wall/privacy", response_class=HTMLResponse)
    async def privacy_choose(request: Request) -> Response:
        form = await posted(request)
        if form is None:
            return gone()
        child = tween_of(form.get("member", ""))
        if child is None:
            return HTMLResponse("", status_code=404)
        privacy = kit.app.services.get(keys.tween_privacy)
        privacy.choose(child, form.get("kind", ""), form.get("scope", ""))
        return privacy_sheet(request, child, said="Changed.")

    @router.get("/wall/talk", response_class=HTMLResponse)
    def talk_page(request: Request, member: str = "") -> Response:
        token = viewer(request)
        if token is None:
            return gone()
        if member == "0":  # "Not you?": ask again
            talking.forget(token)
            return talk_sheet(request, token)
        if member:
            chosen = speaker(member)
            if chosen is None:
                return HTMLResponse("", status_code=404)
            return talk_sheet(request, token, chosen.id)
        return talk_sheet(request, token)

    @router.get("/wall/talk/lines", response_class=HTMLResponse)
    def talk_lines(request: Request, member: str = "") -> Response:
        """The exchange alone, for the open sheet's poll."""
        if viewer(request) is None:
            return gone()
        chosen = speaker(member)
        if chosen is None:
            return HTMLResponse("", status_code=404)
        found = wall_talk.lines(kit.app.services, chosen, WallView(kit.app.services).tz())
        return kit.page(
            request, "wall/_talk_lines.html", member=chosen, lines=found,
            working=answering.busy(chosen.id),
        )  # fmt: skip

    @router.post("/wall/talk", response_class=HTMLResponse)
    async def talk(request: Request) -> Response:
        form = await posted(request)
        token = viewer(request)
        if form is None or token is None:
            return gone()
        if not form.get("member"):
            return HTMLResponse("Who's talking?", status_code=400)
        member = speaker(form["member"])
        if member is None:
            return HTMLResponse("", status_code=404)
        child = child_of(member)
        if child is not None:  # KS3: answered here, within her grants; never the agent
            school_talk().answer(child, str(form.get("text", ""))[: wall_talk.MAX_TEXT])
            await school_talk().settle()  # KT7: what the answer staged
            return talk_sheet(request, token, member.id)
        event = wall_talk.typed(kit.app.services, member, form.get("text", ""))
        if event is not None:  # F80c: answered in the background; the poll brings it
            answering.start(member.id, lambda: hand_over(event))
        return talk_sheet(request, token, member.id)

    @router.post("/wall/say", response_class=HTMLResponse)
    async def say(request: Request) -> Response:
        """A clip from the sheet's mic (multipart: `member`, `audio`)."""
        token = viewer(request)
        if token is None:
            return gone()
        form = await request.form()
        submitted = str(form.get("csrf") or request.headers.get("X-CSRF-Token") or "")
        if not submitted or not hmac.compare_digest(token, submitted):
            raise PermissionError("missing or wrong CSRF token")
        member = speaker(str(form.get("member", "")))
        if member is None:
            return HTMLResponse("Who's talking?", status_code=400)
        clip = form.get("audio")
        if clip is None or isinstance(clip, str):
            return HTMLResponse("No sound came through.", status_code=400)
        audio = await clip.read()
        child = child_of(member)
        if child is not None:  # KS3: only transcribed, then answered within her grants
            heard_text = await hear(child, audio, clip.content_type or "audio/webm")
            if heard_text:
                school_talk().answer(child, heard_text)
                await school_talk().settle()
            return talk_sheet(request, token, member.id, missed=not heard_text)
        db = kit.app.services.store.db
        mark = db.scalar("SELECT COALESCE(MAX(id), 0) FROM message_log")
        await hand_over(wall_talk.said(member, audio, clip.content_type or "audio/webm"))
        heard = db.one(  # F60d: nothing heard says so on the sheet, not only in Telegram
            "SELECT 1 FROM message_log WHERE id > ? AND member_id = ? AND kind = 'transcript'",
            (mark, member.id),
        )
        return talk_sheet(request, token, member.id, missed=heard is None)

    # ----- F60e (idea #263): the body double on the wall ---------------------------------

    def focus_sheet(
        request: Request,
        token: str,
        member_id: int | None = None,
        *,
        refused: str = "",
        finished: str = "",
    ) -> Response:
        """ "Who's this?" (the same choice as Talk), then the pick, or the session going."""
        view = WallView(kit.app.services)
        people = view.people()
        chosen = member_id if member_id is not None else talking.who(token)
        member = next((m for m in people if m.id == chosen), None)
        focusers = [c for c in her_talk() if in_tween(c.id)]  # KT6: a Tween's own sessions
        if member is None and chosen is not None:
            child = next((c for c in focusers if c.id == chosen), None)
            member = kit.app.store.get_member(child.id) if child is not None else None
        if member is not None:
            talking.keep(token, member.id)
        bd = wall_focus.body_double(kit.app.services)
        state = bd.state(member) if bd is not None and member is not None else None
        if state is not None and member is not None:
            state = wall_focus.on_the_wall(state, member.id)
        running = bool(state and state.get("active")) and not finished
        return kit.page(
            request, "wall/_view_focus.html", member=member, state=state, finished=finished,
            refused=refused, modes=wall_focus.MODES, lengths=wall_focus.LENGTHS,
            choices=wall_focus.choices(kit.app.services, member, view.tz()) if member else (),
            people=[(m.id, m.name, view.tone_of(m)) for m in people]
            + [(c.id, c.called, "p0") for c in focusers],
            close_after=0 if running else (10 if finished else CLOSE_AFTER),
        )  # fmt: skip

    @router.get("/wall/focus", response_class=HTMLResponse)
    def focus_page(request: Request, member: str = "") -> Response:
        token = viewer(request)
        if token is None:
            return gone()
        if wall_focus.body_double(kit.app.services) is None:
            return HTMLResponse("", status_code=404)
        if member == "0":
            talking.forget(token)
            return focus_sheet(request, token)
        if member:
            chosen = speaker(member)
            if chosen is None:
                return HTMLResponse("", status_code=404)
            return focus_sheet(request, token, chosen.id)
        return focus_sheet(request, token)

    @router.get("/wall/focus/live", response_class=HTMLResponse)
    def focus_live(request: Request, member: str = "") -> Response:
        """The session alone, for the open sheet's poll."""
        if viewer(request) is None:
            return gone()
        chosen = speaker(member)
        bd = wall_focus.body_double(kit.app.services)
        if chosen is None or bd is None:
            return HTMLResponse("", status_code=404)
        state = wall_focus.on_the_wall(bd.state(chosen), chosen.id)
        return kit.page(request, "wall/_focus_live.html", member=chosen, state=state)

    @router.get("/wall/focus/picture/{session_id:int}/{index:int}")
    def focus_picture(request: Request, session_id: int, index: int, member: str = "") -> Response:
        """A step's picture on the wall: the frame's, for the session's own person only
        (the session page's route needs that person signed in)."""
        if viewer(request) is None:
            return gone()
        chosen = speaker(member)
        bd = wall_focus.body_double(kit.app.services)
        pictures = getattr(bd, "pictures", None)
        found = bd.get(session_id) if bd is not None else None
        if chosen is None or pictures is None or found is None or found.member_id != chosen.id:
            return Response(status_code=404)
        row = pictures.row(session_id, index)
        path = pictures.path(row) if row is not None else None
        if row is None or path is None:
            return Response(status_code=404)
        return FileResponse(path, media_type=row["mime_type"] or "image/png",
                            headers={"Cache-Control": "private, max-age=3600"})  # fmt: skip

    @router.post("/wall/focus/music")
    async def focus_music(request: Request) -> Response:
        """The built-in loop on the wall: their choice and volume, kept as /session keeps
        them, and noted as the session's music once it plays."""
        form = await posted(request)
        if form is None:
            return gone()
        chosen = speaker(form.get("member", ""))
        bd = wall_focus.body_double(kit.app.services)
        if chosen is None or bd is None:
            return Response(status_code=404)
        from themi.accounts.store import InvalidValue
        from themi_home.body_double import BodyDoublePreferences
        from themi_home.body_double_music import LOOPS, set_sound

        store = kit.app.services.store
        try:
            volume = int(form["volume"]) if form.get("volume", "") != "" else None
            set_sound(store, chosen, form.get("sound") or None, volume)
        except (ValueError, InvalidValue):
            return Response(status_code=400)
        if form.get("played"):
            member = store.get_member(chosen.id)
            loop = LOOPS[store.preferences(member.id, BodyDoublePreferences).body_double_sound]
            bd.note_music(member, f"builtin:{loop.key}", loop.name)
        return Response(status_code=204)

    @router.post("/wall/focus/start", response_class=HTMLResponse)
    async def focus_start(request: Request) -> Response:
        form = await posted(request)
        token = viewer(request)
        if form is None or token is None:
            return gone()
        bd = wall_focus.body_double(kit.app.services)
        if bd is None:
            return HTMLResponse("", status_code=404)
        if not form.get("member"):
            return HTMLResponse("Who's this?", status_code=400)
        member = speaker(form["member"])
        if member is None:
            return HTMLResponse("", status_code=404)
        what = form.get("what", "")
        kind, _, number = what.partition(":")
        typed = form.get("typed", "") if kind == "typed" else ""
        if kind == "step" and number.isdigit():  # KT6: one of her project steps
            school = kit.app.services.maybe(keys.school_jobs)
            projects = school.projects if school is not None else None
            step = projects.step(int(number), member.id) if projects is not None else None
            typed = step.text if step is not None else ""
        try:
            await bd.begin_from_page(
                member,
                task_id=int(number) if kind == "task" and number.isdigit() else 0,
                routine_id=int(number) if kind == "routine" and number.isdigit() else 0,
                what=typed,
                mode=form.get("mode", "") if form.get("mode", "") in ("silent", "sprint",
                                                                       "guided") else "",
                minutes=int(form["minutes"]) if form.get("minutes", "").isdigit() else 0,
            )  # fmt: skip
        except ValueError as exc:
            return focus_sheet(request, token, member.id, refused=str(exc))
        return focus_sheet(request, token, member.id)

    @router.post("/wall/focus/act", response_class=HTMLResponse)
    async def focus_act(request: Request) -> Response:
        """A tap on the wall's session: as on /session (`act_from_page`)."""
        form = await posted(request)
        token = viewer(request)
        if form is None or token is None:
            return gone()
        bd = wall_focus.body_double(kit.app.services)
        member = speaker(form.get("member", ""))
        if bd is None or member is None:
            return HTMLResponse("", status_code=404)
        session_id = int(form["session"]) if form.get("session", "").isdigit() else 0
        found = bd.get(session_id)
        if found is None or found.member_id != member.id:
            return HTMLResponse("", status_code=404)
        seq = int(form["seq"]) if form.get("seq", "").lstrip("-").isdigit() else -1
        await bd.act_from_page(member, session_id, form.get("action", ""), seq,
                               form.get("mode", ""))  # fmt: skip
        after = bd.get(session_id)
        if after is not None and after.ended_at is not None and bd.current(member) is None:
            return focus_sheet(
                request, token, member.id, finished=f"The session for {after.label} is over."
            )
        return focus_sheet(request, token, member.id)

    @router.get("/wall/view/weather", response_class=HTMLResponse)
    def weather_view(request: Request) -> Response:
        if viewer(request) is None:
            return gone()
        found = WallViews(WallView(kit.app.services)).weather()
        return sheet(request, "_view_weather.html", view=found) if found else HTMLResponse("")

    @router.get("/wall/view/person/{member_id:int}", response_class=HTMLResponse)
    def person(request: Request, member_id: int, open: int = 0, edit: int = 0) -> Response:
        if viewer(request) is None:
            return gone()
        view = WallView(kit.app.services)  # F65k: `edit`, a task unfolded to change
        return person_view(request, view, member_id, open,
                           editing=editing(view, edit) if edit else None)  # fmt: skip

    @router.get("/wall/view/together", response_class=HTMLResponse)
    def together(request: Request, edit: int = 0) -> Response:
        if viewer(request) is None:
            return gone()
        view = WallView(kit.app.services)
        return together_page(request, view, editing=editing(view, edit) if edit else None)

    # ----- WL6: an app on the frame ----------------------------------------------------

    @router.get("/wall/manifest.webmanifest")
    def manifest() -> JSONResponse:
        """Added to the frame's home screen, /wall opens as its own app: full screen,
        portrait, no browser bars. Nothing private in it."""
        from themi.web.kit import asset

        def icon(name: str, size: int) -> dict[str, str]:
            return {
                "src": asset(f"home/icons/{name}", kit.static_folders),
                "sizes": f"{size}x{size}",
                "type": "image/png",
                "purpose": "any maskable",
            }

        return JSONResponse(
            {
                "name": "Themi Wall",
                "short_name": "Wall",
                "id": "/wall",
                "start_url": "/wall",
                "scope": "/wall",
                "display": "fullscreen",
                "display_override": ["fullscreen", "standalone"],
                "orientation": "any",  # WL10: the wall turns with the frame
                "background_color": "#e8ece6",
                "theme_color": "#e8ece6",
                "icons": [icon("icon-192.png", 192), icon("icon-512.png", 512)],
            },
            media_type="application/manifest+json",
        )

    @router.get("/wall/sw.js")
    def service_worker() -> Response:
        """The frame's last good screen, for when Themi can't be reached (WL6)."""
        from themi.web.kit import static_file

        body = static_file("home/wall-sw.js", kit.static_folders).read_text()
        return Response(
            body,
            media_type="text/javascript",
            headers={"Service-Worker-Allowed": "/wall", "Cache-Control": "no-cache"},
        )

    # ----- WL5b: List, Dish and Note --------------------------------------------------

    def views() -> WallViews:
        return WallViews(WallView(kit.app.services))

    def list_sheet(request: Request, which: str, opened: int = 0, said: str = "") -> Response:
        found = list_view(views(), which, opened, said)
        if found is None:
            return HTMLResponse("")
        response = sheet(request, "_view_list.html", view=found)
        if said:
            response.headers["HX-Trigger"] = "wall-refresh"
        return response

    @router.get("/wall/view/list/{which:path}", response_class=HTMLResponse)
    def list_page(request: Request, which: str, open: int = 0) -> Response:
        if viewer(request) is None:
            return gone()
        return list_sheet(request, which, open)

    @router.post("/wall/view/list/{which:path}", response_class=HTMLResponse)
    async def list_change(request: Request, which: str) -> Response:
        form = await posted(request)
        if form is None:
            return gone()
        found = list_view(views(), which)
        if found is None:
            return HTMLResponse("")
        op, text = form.get("op", ""), form.get("text", "").strip()[:200]
        people = {m.id: m for m in WallView(kit.app.services).people()}
        row = next((r for r in found.rows if str(r.id) == form.get("id")), None)
        whose = which.removeprefix("todo/")
        owner = people.get(int(whose)) if whose.isdigit() else None
        by = owner or next(iter(people.values()), None)
        if by is None:
            return HTMLResponse("")
        payload: dict[str, Any] = {"op": op, "by": by.id}
        if found.named:  # F59e (idea #254): a household list: tick, put back, add
            list_id = int(which.removeprefix("list/"))
            back = next((r for r in found.ticked if str(r.id) == form.get("id")), None)
            if op == "add" and text:
                payload.update(op="list_add", list=list_id, text=text)
                summary = f"Add {text} to {found.title} {WHERE}"
            elif op == "tick" and row is not None:
                said = await stage_list_tick(by, list_id, found.title, row.id, row.title, True)
                return list_sheet(request, which, said=said)
            elif op == "untick" and back is not None:
                said = await stage_list_tick(by, list_id, found.title, back.id, back.title, False)
                return list_sheet(request, which, said=said)
            else:
                return list_sheet(request, which)
            outcome = await kit.app.services.autonomy.stage(
                TAP, by, summary, payload, TAP, requested=True
            )
            return list_sheet(request, which, said=outcome.message)
        if op == "add" and text:
            if found.groceries:  # the grocery list's own way in, through its own category
                outcome = await stage_groceries(by, [text])
                return list_sheet(request, which, said=outcome)
            payload.update(text=text, owner=owner.id if owner else None)
            summary = f"Add {text} to {found.title} {WHERE}"
        elif row is None:
            return list_sheet(request, which)
        elif op == "bought" and found.groceries:
            return list_sheet(request, which, said=await stage_bought(by, row.title))
        elif op in ("tomorrow", "nextweek", "family") and not found.groceries:
            payload["task"] = row.id
            summary = f"{row.title}: {OP_WORDS[op]} {WHERE}"
        elif op == "give" and form.get("to", "").isdigit() and int(form["to"]) in people:
            payload.update(task=row.id, to=int(form["to"]))
            summary = f"Give {row.title} to {people[int(form['to'])].name} {WHERE}"
        elif op == "words" and text and not found.groceries:
            payload.update(task=row.id, text=text)
            summary = f"Reword {row.title} as {text} {WHERE}"
        else:
            return list_sheet(request, which, row.id)
        outcome = await kit.app.services.autonomy.stage(
            TAP, by, summary, payload, TAP, requested=True
        )
        return list_sheet(request, which, said=outcome.message)

    async def stage_list_tick(
        by: Member, list_id: int, title: str, item_id: int, name: str, done: bool
    ) -> str:
        """F59e, F69b: a household list's item ticked off (or put back), from its List view
        or its card on the wall."""
        payload = {"op": "list_tick" if done else "list_untick", "by": by.id, "list": list_id,
                   "item": item_id}  # fmt: skip
        summary = (
            f"{name} ticked off {title} {WHERE}" if done else f"{name} back on {title} {WHERE}"
        )
        outcome = await kit.app.services.autonomy.stage(
            TAP, by, summary, payload, TAP, requested=True
        )
        return outcome.message

    async def stage_bought(by: Member, title: str) -> str:
        """WL5b, F69b: a grocery bought, from the List view or its card on the wall."""
        payload = {"op": "bought", "by": by.id, "text": title.lower()}
        outcome = await kit.app.services.autonomy.stage(
            TAP, by, f"{title} bought, {WHERE}", payload, TAP, requested=True
        )
        return outcome.message

    @router.post("/wall/smalls/tap", response_class=HTMLResponse)
    async def small_tap(request: Request) -> Response:
        """F69b: an item ticked off (or put back) on its list's card at the foot of the wall.
        Answers with the strip, already changed."""
        form = await posted(request)
        if form is None:
            return gone()
        view = WallView(kit.app.services)
        people = view.people()
        small = next((s for s in view.smalls() if s.key == form.get("list")), None)
        row = next((r for r in small.rows if str(r.id) == form.get("id")), None) if small else None
        op = form.get("op", "")
        if small is not None and row is not None and row.tappable and people:
            by = people[0]
            if small.key == GROCERIES and op == "tick" and not row.done:
                await stage_bought(by, row.name)
            elif (
                small.opens == "list" and op in ("tick", "untick") and row.done == (op == "untick")
            ):
                list_id = int(small.key.removeprefix("list:"))
                await stage_list_tick(by, list_id, small.name, row.id, row.name, op == "tick")
            view = WallView(kit.app.services)
        return kit.page(request, "wall/_smalls.html", screen=view.screen())

    async def stage_groceries(by: Member, names: list[str]) -> str:
        from themi_home.groceries import CATEGORY, EXECUTOR, list_summary

        outcome = await kit.app.services.autonomy.stage(
            CATEGORY, by, list_summary(names), {"items": names}, EXECUTOR, requested=True
        )
        return outcome.message

    def dishes(
        request: Request, item_id: int = 0, said: str = "", undo: dict[str, str] | None = None
    ) -> HTMLResponse:
        """WL9b: Things to cook, with `item_id` unfolded (its ingredients, Start cooking).
        F64g: `undo`, the change just made, offered back for a few seconds."""
        found = dishes_view(views(), item_id, said)
        if found is None:
            return HTMLResponse("")
        return sheet(request, "_view_dishes.html", view=found, undo=undo)

    @router.post("/wall/view/dishes", response_class=HTMLResponse)
    async def dishes_change(request: Request) -> Response:
        """F64g (idea #271): Things to cook edited on the wall: add a dish, rename one, Made
        it (ticked off, as cooking it does), Remove (off without being made), and Undo."""
        form = await posted(request)
        if form is None:
            return gone()
        found = dishes_view(views())
        people = WallView(kit.app.services).people()
        if found is None or not people:
            return HTMLResponse("")
        op, text = form.get("op", ""), " ".join(form.get("text", "").split())[:200]
        named = dict(found.dishes)
        item = int(form["id"]) if form.get("id", "").isdigit() else 0
        payload: dict[str, Any] = {"by": people[0].id, "list": found.list_id}
        undo: dict[str, str] | None = None
        opened = 0
        if op in ("add", "undo_remove") and text:
            payload.update(op="list_add", text=text)
            summary = f"Add {text} to {found.title} {WHERE}"
        elif op == "rename" and item in named and text and text != named[item]:
            payload.update(op="list_rename", item=item, text=text)
            summary = f"Rename {named[item]} as {text} {WHERE}"
            opened = item
        elif op == "made" and item in named:
            payload.update(op="list_tick", item=item)
            summary = f"{named[item]} made, ticked off {found.title} {WHERE}"
            undo = {"op": "undo_made", "id": str(item), "label": f"{named[item]} ticked off."}
        elif op == "remove" and item in named:
            payload.update(op="list_remove", item=item)
            summary = f"Take {named[item]} off {found.title} {WHERE}"
            undo = {"op": "undo_remove", "text": named[item], "label": f"{named[item]} taken off."}
        elif op == "undo_made" and item:
            payload.update(op="list_untick", item=item)
            summary = f"Put a dish back on {found.title} {WHERE}"
        else:
            return dishes(request, item if item in named else 0)
        outcome = await kit.app.services.autonomy.stage(
            TAP, people[0], summary, payload, TAP, requested=True
        )
        if outcome.action.status != "done":
            undo = None
        return dishes(request, opened, outcome.message, undo)

    # ----- F69a: which lists the strip shows -------------------------------------------

    def lists_sheet(request: Request) -> HTMLResponse:
        view = WallView(kit.app.services)
        people = view.people()
        skip = kit.app.services.store.household(WallSettings).skip_empty_lists
        lists = WallLists(kit.app.services)
        offered = lists.offered(people)
        rows = [
            {
                "key": o.key,
                "name": o.name,
                "sub": chosen_words(o, skip),
                "shown": o.shown,
                "pinned": o.pinned,
            }
            for o in offered
        ]
        return sheet(
            request,
            "_view_lists.html",
            rows=rows,
            skip=skip,
            on_wall=len(lists.shown(people, skip_empty=skip)),
            tone=view.together_tone(),
        )

    @router.get("/wall/view/lists", response_class=HTMLResponse)
    def lists_page(request: Request) -> Response:
        if viewer(request) is None:
            return gone()
        return lists_sheet(request)

    @router.post("/wall/view/lists", response_class=HTMLResponse)
    async def lists_change(request: Request) -> Response:
        """F69a: a list on or off the strip, pinned or not, up or down; or Skip empty lists.
        Like the week's calendar chips (F55f), a choice about the wall, made from it; the
        household's first member is recorded as who."""
        form = await posted(request)
        if form is None:
            return gone()
        op = form.get("op", "")
        if op == "skip":
            from themi.accounts import SYSTEM

            skip = kit.app.services.store.household(WallSettings).skip_empty_lists
            kit.app.services.store.save_household(SYSTEM, WallSettings, skip_empty_lists=not skip)
        else:
            people = WallView(kit.app.services).people()
            by = people[0] if people else None
            WallLists(kit.app.services).change(people, form.get("key", ""), op, by)
        return refreshed(lists_sheet(request))

    @router.get("/wall/view/dishes", response_class=HTMLResponse)
    def dishes_page(request: Request) -> Response:
        if viewer(request) is None:
            return gone()
        return dishes(request)

    @router.get("/wall/view/dish/{item_id:int}", response_class=HTMLResponse)
    def dish_page(request: Request, item_id: int) -> Response:
        if viewer(request) is None:
            return gone()
        return dishes(request, item_id)

    @router.post("/wall/view/dish/{item_id:int}/add", response_class=HTMLResponse)
    async def dish_add(request: Request, item_id: int) -> Response:
        """Add the rest to Groceries: the ingredients not ticked as in the house, and not
        already on the list, once each, through the grocery list's own category."""
        if await posted(request) is None:
            return gone()
        found = dish_view(views(), item_id)
        if found is None:
            return HTMLResponse("")
        have = set((await request.form()).getlist("have"))
        groceries = kit.app.services.maybe(keys.groceries)
        rest = [
            name
            for name in found.ingredients
            if name not in have and (groceries is None or not groceries.is_needed(name))
        ]
        people = WallView(kit.app.services).people()
        said = "Everything's in the house or on the list already."
        if rest and people:
            said = await stage_groceries(people[0], rest)
        return dishes(request, item_id, said)

    @router.post("/wall/view/dish/{item_id:int}/cook", response_class=HTMLResponse)
    async def dish_cook(request: Request, item_id: int) -> Response:
        """Start cooking: a cooking session for whoever's cooking. Its cook screen opens on
        their phone (the frame isn't anyone's own sign-in)."""
        form = await posted(request)
        if form is None:
            return gone()
        found = dish_view(views(), item_id)
        cooking = kit.app.services.maybe(keys.cooking)
        people = {m.id: m for m in WallView(kit.app.services).people()}
        cook = people.get(int(form.get("by", "0") or 0))
        recipe = recipe_named(views(), found.name) if found else None
        if found is None or cooking is None or cook is None or recipe is None:
            return HTMLResponse("")
        from themi_home.cooking import TooMany

        try:
            await cooking.start(cook, recipe)
        except TooMany as many:  # F64e: three on the go already
            said = (f"{cook.name} has {len(many.going)} recipes on the go already "
                    f"({cooking.going_text(many.going)}). Stop one first.")  # fmt: skip
            return dishes(request, item_id, said)
        said = f"Started {recipe.name}. The cook screen is on {cook.name}'s phone."
        return dishes(request, item_id, said)

    @router.get("/wall/view/note", response_class=HTMLResponse)
    def note_page(request: Request) -> Response:
        if viewer(request) is None:
            return gone()
        found = note_view(views())
        return sheet(request, "_view_note.html", view=found) if found else HTMLResponse("")

    @router.post("/wall/view/note", response_class=HTMLResponse)
    async def note_answer(request: Request) -> Response:
        """They're in (asks who; Both of us), Later tonight (back at 9 pm), In the morning
        (off the wall until then: the morning message has it), Got it (an alert); F59d: the
        card's ✕ ("dismiss"), quiet as In the morning or Got it, with no sheet."""
        form = await posted(request)
        if form is None:
            return gone()
        view = WallView(kit.app.services)
        note = view.note()
        found = note_view(views())
        if note is None or found is None:
            return HTMLResponse("")
        answer = form.get("answer", "")
        now = view.now()
        people = {m.id: m for m in view.people()}
        if answer == "done" and note.task_id is not None:
            if note.both and not form.get("by"):
                return sheet(request, "_view_note.html", view=replace(found, asking=True))
            raw = form.get("by", "")
            by = (
                next(iter(people.values()), None)
                if raw == "both"
                else people.get(int(raw))
                if raw.isdigit()
                else people.get(note.assignee or 0)
            )
            if by is None:
                return sheet(request, "_view_note.html", view=found)
            await stage(by, note.key, WallItem(note.key, note.text.split(" is still")[0]))
            said = "Thank you, both." if raw == "both" else f"Thank you, {by.name}."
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
            return sheet(request, "_view_note.html", view=found)
        response = sheet(request, "_view_note.html", view=replace(found, said=said))
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    @router.post("/wall/alert", response_class=HTMLResponse)
    async def alert_answer(request: Request) -> Response:
        """WA2: a tap on an alert card (We're off, Quiet, Not going, Got it). Kept for every
        frame; nothing is sent or changed elsewhere, but for Cancel on a running timer (F84).
        The alerts come back redrawn."""
        form = await posted(request)
        if form is None:
            return gone()
        key, answer = form.get("key", ""), form.get("answer", "")
        view = WallView(kit.app.services)
        card = next((a for a in view.alerts() if key == a.key or key in a.parts), None)
        if answer in ANSWERS and card is not None:
            if card.kind == "parcel":  # PD4: the parcels remember, not the card
                await answer_parcel(kit.app.services, key, answer, card)
            elif answer == SKIP_STOP and card.kind == "leave":  # RS6: the plan, not the card
                travel = kit.app.services.maybe(keys.travel)
                if travel is not None:
                    await travel.skip_stop(card.key.removeprefix("leave:"))
            elif answer == CANCEL:  # F84: the timer itself, so every screen agrees
                if card.kind == "kitchen" and any(b.answer == CANCEL for b in card.buttons):
                    await cancel_timer(kit.app.services, card.key)
            else:
                answer_alert(kit.app.services, key, answer)
        return kit.page(request, "wall/_alerts.html", screen=WallView(kit.app.services).screen())

    @router.post("/wall/alert/sound")
    async def alert_sound(request: Request) -> Response:
        """WA5: whether a trill played on the frame, and the browser's reason when it didn't
        ("NotAllowedError": no touch yet), so a silent frame can be read from the log."""
        form = await posted(request)
        if form is None:
            return gone()
        sound = re.sub(r"[^a-z-]", "", form.get("sound", ""))[:20]
        outcome = " ".join(form.get("outcome", "").split())[:40]
        detail = " ".join(form.get("detail", "").split())[:160]
        log.info("Wall sound %s: %s %s", sound, outcome, detail)
        return Response(status_code=204)

    @router.get("/wall/pair", response_class=HTMLResponse)
    def pair_form(request: Request) -> Response:
        if frame(request) is not None:
            return RedirectResponse("/wall", status_code=303)
        return pair_page(request)

    @router.post("/wall/pair")
    async def pair(request: Request) -> Response:
        if devices.locked():
            return pair_page(
                request, 429, "Too many wrong codes. Wait ten minutes, then ask for a new one."
            )
        form = await request.form()
        token = devices.pair(str(form.get("code", "")), str(form.get("name", "")))
        if token is None:
            return pair_page(
                request,
                400,
                "That code didn't work. Codes last ten minutes and work once: "
                "ask for a new one on the Wall frames page.",
            )
        response = RedirectResponse("/wall", status_code=303)
        response.set_cookie(
            WALL_COOKIE,
            token,
            max_age=int(COOKIE_AGE.total_seconds()),
            httponly=True,
            samesite="lax",
            secure=kit.ctx.secure_cookies,
        )
        return response

    def wall_columns() -> WallColumns:
        return WallColumns(kit.app.services.store.db)

    def frames_page(request: Request, session: Any, **values: Any) -> HTMLResponse:
        members = kit.app.services.store.list_members()
        skip_empty = kit.app.services.store.household(WallSettings).skip_empty_lists
        return kit.with_flash(
            request,
            "wall/frames.html",
            session,
            frames=devices.all(),
            displays=DISPLAYS,
            layouts=LAYOUTS,
            columns=wall_columns().layout(members),
            chosen=bool(wall_columns().chosen()),
            calendars=list(WallCalendars(kit.app.services.store.db).known(members).values()),
            hidden_calendars=WallCalendars(kit.app.services.store.db).hidden(),
            wall_lists=[
                (o, chosen_words(o, skip_empty))
                for o in WallLists(kit.app.services).offered(members)
            ],
            tones=TONES,
            strip_from=STRIP_FROM,
            **values,
        )

    @router.get("/wall/frames", response_class=HTMLResponse)
    def frames(request: Request) -> HTMLResponse:
        return frames_page(request, kit.admin(request))

    @router.post("/wall/frames/code", response_class=HTMLResponse)
    async def new_code(request: Request) -> HTMLResponse:
        session, _ = await kit.checked(request, admin=True)
        code = devices.new_code(session.member)
        return frames_page(
            request,
            session,
            code=f"{code[:3]} {code[3:]}",
            minutes=int(CODE_TTL.total_seconds() // 60),
        )

    @router.post("/wall/frames/columns")
    async def save_columns(request: Request) -> Response:
        """F53: People on the wall. Save keeps the colours; Up or Down moves a column (and
        keeps the colours on the form too); Put them back goes back to the defaults."""
        session, form = await kit.checked(request, admin=True)
        back = "/wall/frames#columns"
        if form.get("reset"):
            wall_columns().reset()
            return kit.redirect(back, "The wall's columns are back as they were.")
        members = kit.app.services.store.list_members()
        order = [k for k in str(form.get("order", "")).split(",") if k]
        tones = {k: str(form[f"tone_{k}"]) for k in order if f"tone_{k}" in form}
        said = "Saved the colours."
        move = str(form.get("move", ""))
        key, _, way = move.rpartition(":")
        if key and way in ("up", "down"):
            order = moved(order, key, -1 if way == "up" else 1)
            said = "Moved."
        try:
            wall_columns().save(session.member, members, order, tones)
        except BadLayout as exc:
            return kit.redirect(back, f"{exc} Nothing changed.")
        return kit.redirect(back, f"{said} The wall shows it at its next refresh.")

    @router.post("/wall/frames/calendars")
    async def save_calendars(request: Request) -> Response:
        """F55f: the calendars shown in the week ahead; the ones not ticked are off there."""
        session, _ = await kit.checked(request, admin=True)
        shown = {str(v) for v in (await request.form()).getlist("shown")}
        members = kit.app.services.store.list_members()
        calendars = WallCalendars(kit.app.services.store.db)
        calendars.save((k for k in calendars.known(members) if k not in shown), session.member)
        return kit.redirect(
            "/wall/frames#calendars", "Saved. The wall shows it at its next refresh."
        )

    @router.post("/wall/frames/lists")
    async def save_lists(request: Request) -> Response:
        """F69a: the lists at the foot of the wall, as on the wall's own Choose lists."""
        session, form = await kit.checked(request, admin=True)
        key, _, op = str(form.get("change", "")).rpartition(":")
        members = kit.app.services.store.list_members()
        changed = WallLists(kit.app.services).change(members, key, op, session.member)
        said = "Saved. The wall shows it at its next refresh." if changed else "Nothing changed."
        return kit.redirect("/wall/frames#lists", said)

    @router.post("/wall/frames/{device_id:int}/layout")
    async def save_layout(request: Request, device_id: int) -> Response:
        """WL10: a frame's Layout: follow the screen, always portrait or always landscape."""
        _, form = await kit.checked(request, admin=True)
        done = devices.set_layout(device_id, str(form.get("layout", "")))
        said = "Saved. The frame shows it at its next refresh." if done else "Nothing changed."
        return kit.redirect(f"/wall/frames#frame-{device_id}", said)

    @router.post("/wall/frames/{device_id:int}/revoke")
    async def revoke(request: Request, device_id: int) -> Response:
        await kit.checked(request, admin=True)
        done = devices.revoke(device_id)
        return kit.redirect(
            "/wall/frames", "Signed that frame out." if done else "That frame was already gone."
        )

    return router


def chosen_words(o: OfferedList, skip_empty: bool) -> str:
    """F69a: a list's line under its name when choosing: "6 items", "Empty", and why it
    isn't on the wall when it isn't."""
    ideas = o.named is not None and bool(COOKING.search(o.name))
    noun = "idea" if ideas else "item"
    words = f"{o.count} {noun}{'' if o.count == 1 else 's'}" if o.count else "Empty"
    if not o.shown:
        return f"{words} · not on the wall"
    if not o.count and skip_empty and o.key != GROCERIES:
        return f"{words} · hidden until something goes on it"
    return words


class WallModule(Module):
    """WL1: the wall page for the Cozyla frame, and the frame's own sign-in."""

    name = NAME
    message_kinds = (
        MessageKind("chores", "capacity"),
        MessageKind("todos", "receptivity"),
        MessageKind("wall", "receptivity"),
        MessageKind("kitchen", "receptivity"),
        MessageKind("leave", "receptivity"),
        MessageKind("parcel", "receptivity"),
    )
    title = "Wall"
    group = YOUR_DAY
    summary = (
        "A page for the frame on the wall: today's timeline, each of you and what you share, "
        "and the week ahead."
    )
    cost = "Free"
    migrations = Path(__file__).parent / "wall_schema"
    ownership = own.tables(  # MG1
        {
            "wall_alert_answers": own.HOUSEHOLD,
            "wall_columns": own.HOUSEHOLD,
            "wall_devices": own.HOUSEHOLD,
            "wall_family_order": own.HOUSEHOLD,
            "wall_hidden_calendars": own.HOUSEHOLD,
            "wall_note_quiet": own.HOUSEHOLD,
            "wall_pairing_codes": own.HOUSEHOLD,
            "wall_pairing_misses": own.HOUSEHOLD,
            "wall_strip_lists": own.HOUSEHOLD,
            "wall_task_order": own.HOUSEHOLD,
        }
    )
    household = WallSettings  # WL6: when the wall goes quiet for the night
    website = "Pair the frame on Wall frames (/wall/frames), then open /wall/pair on it."

    def install(self, ctx: ModuleContext) -> None:
        ctx.provide(WallDevices(ctx.services.store.db))
        ctx.provide(wall_talk.Answering())  # F80c
        ctx.executor(TAP, WallTaps(ctx.services).execute)
        ctx.web(
            routes,
            MenuEntry(  # F66f, idea #290: the wall, from any browser signed in to the site
                "/wall",
                "The wall",
                "What the frame on the wall shows, in a tab of its own",
                "Household",
                90,
                bar_label="Wall",
                icon=icons.WALL,
                new_tab=True,
            ),
            MenuEntry(
                "/wall/frames",
                "Wall frames",
                "Pair the frame on the wall, or sign one out",
                "Admin",
                20,
                admin_only=True,
            ),
        )
