"""AP5: My Themi on the wall: someone's own website on the frame for a few minutes, once they
say so on their phone.

The frame shows a number, and the person whose name was pressed gets the same number with
"Open it" and "Not me", never on the wall. Nothing is typed on a screen guests can see. The
visit itself is the core's (`WebAuth.start_visit`, AP4); asking for one is the wall's.

An ask is good for ASK_TTL, on the frame it was made on, once. A frame has one at a time;
someone is asked ASKS_ALLOWED times in ASKED_WITHIN at most, and not at all for that long
after "Not me"."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from themi import clock
from themi.accounts import Member
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import MessageKind
from themi.channels.outbox import Priority
from themi.channels.surfaces import answers_on
from themi.localtime import to_utc_iso
from themi.web.auth import WebAuth
from themi_home.wall_devices import WallDevice
from themi_home.wall_view import WallSettings

if TYPE_CHECKING:
    from themi.core.services import Services

BUTTON = "wall_visit"
KIND = MessageKind("wall_visit", "neither", timing="answer", private=True, as_written=True)
ASK_TTL = timedelta(minutes=2)
ASKS_ALLOWED = 3
ASKED_WITHIN = timedelta(minutes=10)
WALL, WEBSITE = "wall", "web_chat"

State = Literal["asked", "yes", "opened", "no", "dropped", "late"]

TOO_OFTEN = "That's been asked a few times just now. Try again in ten minutes."
NOT_SENT = "Themi couldn't write to {name} just now."
OVER = "That's no longer waiting. Press My Themi on the wall to ask again."
OPENING = "Opening your Themi on the {where}."
OPENED = "Your Themi is open on the {where}. It closes after {minutes} minutes without a touch."
LEFT = "Left closed. Nobody can ask again for ten minutes."


class CantAsk(Exception):
    """Why not, in words for the wall."""


@dataclass(frozen=True)
class Ask:
    id: int
    device_id: int
    member_id: int
    number: int
    opens: str
    state: State
    message_id: int | None
    on_phone: bool = True


def screen_key(device_id: int) -> str:
    """The frame, as a visit's screen."""
    return f"wall:{device_id}"


class WallVisits:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.db = services.store.db
        self.auth = WebAuth(services.store)

    def settings(self) -> WallSettings:
        return self.services.store.household(WallSettings)

    # ----- asking -----------------------------------------------------------------------

    async def ask(self, device: WallDevice, member: Member, opens: str = "") -> Ask:
        """Ask `member`, away from the wall, to open their Themi on `device`."""
        now = clock.now()
        since = to_utc_iso(now - ASKED_WITHIN)
        recent = self.db.query(
            "SELECT state FROM wall_visit_asks WHERE member_id = ? AND asked_at > ?",
            (member.id, since),
        )
        # "Not me" says nothing to the wall about why.
        if len(recent) >= ASKS_ALLOWED or any(row["state"] == "no" for row in recent):
            raise CantAsk(TOO_OFTEN)
        number = 10 + secrets.randbelow(90)
        with self.db.transaction():
            self.drop(device.id)
            self.db.execute("DELETE FROM wall_visit_asks WHERE asked_at <= ?", (since,))
            ask_id = self.db.execute(
                "INSERT INTO wall_visit_asks (device_id, member_id, number, opens, asked_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (device.id, member.id, number, opens, to_utc_iso(now)),
            )
        name, them = self._away_from_the_wall(member)
        what = "the cook screen" if opens else "your Themi"
        buttons = [
            Button("Open it", BUTTON, {"ask": ask_id, "answer": "yes"}),
            Button("Not me", BUTTON, {"ask": ask_id, "answer": "no"}),
        ]
        with answers_on(member.id, name):
            sent = await self.services.outbox.send(
                them,
                f"Open {what} on the {device.name}? It shows {number}. "
                "Anyone in the room can see it.",
                priority=Priority.NORMAL,
                kind=KIND.name,
                buttons=buttons,
                expires=now + ASK_TTL,
            )
        if sent.status != "sent":
            self._set(ask_id, "dropped")
            raise CantAsk(NOT_SENT.format(name=member.called))
        self.db.execute(
            "UPDATE wall_visit_asks SET message_id = ? WHERE id = ?", (sent.message_id, ask_id)
        )
        return Ask(ask_id, device.id, member.id, number, opens, "asked", sent.message_id,
                   on_phone=name != WEBSITE)  # fmt: skip

    def _away_from_the_wall(self, member: Member) -> tuple[str, Member]:
        """Where they're written to that isn't the wall: their phone's chat, or the website's
        (where it waits, if they haven't opened it yet)."""
        channels = self.services.channels
        name = next((n for n in channels.surfaces(member) if n != WALL), None)
        if name is not None:
            return name, member
        if WEBSITE not in channels:
            raise CantAsk(NOT_SENT.format(name=member.called))
        website: Any = channels.get(WEBSITE)
        return WEBSITE, website.join(member)

    # ----- their answer -----------------------------------------------------------------

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        ask = self.get(int(event.button.payload["ask"]))
        said = OVER
        if ask is not None and ask.member_id == event.member.id and ask.state == "asked":
            yes = event.button.payload["answer"] == "yes"
            self._set(ask.id, "yes" if yes else "no")
            said = OPENING.format(where=self._where(ask)) if yes else LEFT
        if event.button.message_id is not None:
            await self.services.outbox.edit(event.member, event.button.message_id, said)

    # ----- the frame, waiting -------------------------------------------------------------

    def get(self, ask_id: int) -> Ask | None:
        row = self.db.one("SELECT * FROM wall_visit_asks WHERE id = ?", (ask_id,))
        if row is None:
            return None
        state = row["state"]
        late = clock.now() - datetime.fromisoformat(row["asked_at"]) >= ASK_TTL
        if late and state in ("asked", "yes"):
            state = "late"
        return Ask(
            row["id"], row["device_id"], row["member_id"], row["number"], row["opens"], state,
            row["message_id"],
        )  # fmt: skip

    def waiting(self, device: WallDevice, ask_id: int) -> Ask | None:
        """The ask this frame made; another frame's isn't its business."""
        ask = self.get(ask_id)
        return ask if ask is not None and ask.device_id == device.id else None

    async def open(self, device: WallDevice, ask: Ask) -> str | None:
        """They said yes: the visit's cookie value, once."""
        used = self.db.update(
            "UPDATE wall_visit_asks SET state = 'opened' WHERE id = ? AND state = 'yes'",
            (ask.id,),
        )
        if not used:
            return None
        member = self.services.store.get_member(ask.member_id)
        minutes = self.settings().visit_minutes
        token = self.auth.start_visit(
            member, device.name, screen_key(device.id), "/wall", idle=timedelta(minutes=minutes)
        )
        if ask.message_id is not None:
            said = OPENED.format(where=device.name, minutes=minutes)
            await self.services.outbox.edit(member, ask.message_id, said)
        return token

    # ----- ending -----------------------------------------------------------------------

    def drop(self, device_id: int) -> None:
        """This frame's ask, if it has one, is no longer waiting."""
        self.db.execute(
            "UPDATE wall_visit_asks SET state = 'dropped' WHERE device_id = ? "
            "AND state IN ('asked', 'yes')",
            (device_id,),
        )

    def back_to_the_wall(self, device_id: int) -> None:
        """The frame shows the wall again, so nobody's website is a step back from it."""
        self.auth.end_visits(screen_key(device_id), only="")

    def signed_out(self, device_id: int) -> None:
        self.drop(device_id)
        self.auth.end_visits(screen_key(device_id))

    def _where(self, ask: Ask) -> str:
        return self.db.scalar("SELECT name FROM wall_devices WHERE id = ?", (ask.device_id,))

    def _set(self, ask_id: int, state: State) -> None:
        self.db.execute("UPDATE wall_visit_asks SET state = ? WHERE id = ?", (state, ask_id))
