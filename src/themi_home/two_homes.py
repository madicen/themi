"""HH15 (Themi Two Homes Plan): separated parents each have a Themi of their own, linked for the
child they share.

A guardian in each home links the child, once: one shows a code (15 minutes, one use), the
other enters it with that Themi's address, and each is asked "Is this the same child?". Nothing
crosses until both say yes: whoever entered the code sees the other's name for the child and
birthday first, and their own cross only with their yes.

The link is for one child. It uses the keys two Themis pair with (MG2), but not their list, so
neither home may move an account here or read a calendar. It answers only what's in `answers`
(the plan's "What's shared"), and refuses the rest.

Either home ends it, at any time: each keeps its copy, and the other is told once, never who.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Child, Member
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import MessageKind
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.migration.pairing import ALPHABET, CODE_LIFE, MISSES, Pairing
from themi.modules import Module, ModuleContext, Outside, Said, icons
from themi_home import keys
from themi_home.children import Children
from themi_home.groups import CHILDREN
from themi_home.home_groups import TWO_HOMES
from themi_home.two_homes_settings import TwoHomesPreferences
from themi_home.two_homes_wire import (
    WAIT,
    HomesError,
    Send,
    Unreachable,
    checked,
    home_url,
    plain,
    post,
    signed,
)

if TYPE_CHECKING:
    from themi_home.two_homes_card import OtherCards
    from themi_home.two_homes_days import WhoseDays
    from themi_home.two_homes_doses import DosesElsewhere
    from themi_home.two_homes_entries import Schedule
    from themi_home.two_homes_handover import Handovers
    from themi_home.two_homes_record import Record

log = logging.getLogger(__name__)

NAME = "two_homes"
KIND = "two_homes"
DOSES = "two_homes_doses"  # HH17: two doses too close, one in each home
DAYS = "two_homes_days"  # HH18: days the other home suggests, and the answer to ours
SCHEDULE = "two_homes_schedule"  # HH18: another time for something of the child's
HANDOVER = "two_homes_handover"  # HH20
PAGE = "/children/home"
DAYS_PAGE = "/children/days"
TELL_FOR = timedelta(days=30)
NOT_YOURS = "Only a child's guardian can do that."
BAD_CODE = "That code isn't right, or it has run out. Ask for a new one."

Answer = Callable[["Link", dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class Link:
    id: int
    child_id: int
    state: str  # "code", "asked", "linked", "ended"
    key: str
    url: str
    sign: str
    their_name: str
    their_birth: date | None
    ours_yes: bool
    theirs_yes: bool
    shares: frozenset[str]
    house_sees: bool
    tell: str
    linked_at: datetime | None
    ended_at: datetime | None
    heard_at: datetime | None

    @property
    def linked(self) -> bool:
        return self.state == "linked"


@dataclass(frozen=True)
class More:
    """Something a guardian may add to what crosses: its switch, and what's sent."""

    id: str
    title: str
    says: Callable[[Child], list[str]] | None = None  # None: it changes what's sent already


def _hash(code: str) -> str:
    return hashlib.sha256(code.replace("-", "").strip().upper().encode()).hexdigest()


def _when(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class TwoHomes:
    """The links (`keys.two_homes`)."""

    def __init__(self, services: Services, pairing: Pairing, children: Children) -> None:
        self.services = services
        self.pairing = pairing
        self.children = children
        self.store = services.store
        self.db = services.store.db
        self.send: Send = post
        self.misses = 0
        self.more: list[More] = []
        # What a linked home may ask or tell, by name: anything else is refused.
        self.answers: dict[str, Answer] = {}
        self.on_linked: list[Callable[[Link], Awaitable[None]]] = []
        self.on_ended: list[Callable[[Link], Awaitable[None]]] = []
        # Its parts, given in `install`
        self.record: Record  # HH16
        self.days: WhoseDays  # HH18
        self.schedule: Schedule
        self.handovers: Handovers  # HH20
        self.doses: DosesElsewhere  # HH17
        self.cards: OtherCards  # HH22

    # ----- reading ----------------------------------------------------------------------

    def _link(self, row: dict[str, Any]) -> Link:
        theirs: dict[str, str] = {}
        if row["their_child"]:
            theirs = json.loads(self.store.cipher.decrypt(row["their_child"]).reveal())
        born = theirs.get("born")
        return Link(
            row["id"], row["child_id"], row["state"], row["link_key"] or "", row["their_url"],
            row["their_sign"], theirs.get("name", ""), date.fromisoformat(born) if born else None,
            bool(row["ours_yes"]), bool(row["theirs_yes"]), frozenset(json.loads(row["shares"])),
            bool(row["house_sees"]), row["tell"], _when(row["linked_at"]), _when(row["ended_at"]),
            _when(row["heard_at"]),
        )  # fmt: skip

    def get(self, link_id: int) -> Link | None:
        row = self.db.one("SELECT * FROM two_homes_links WHERE id = ?", (link_id,))
        return self._link(row) if row else None

    def of(self, child_id: int) -> Link | None:
        """The child's link: the one that's made or being made, else the last that was linked."""
        row = self.db.one(
            "SELECT * FROM two_homes_links WHERE child_id = ? AND (state != 'ended' OR linked_at "
            "IS NOT NULL) ORDER BY state = 'ended', id DESC LIMIT 1",
            (child_id,),
        )
        return self._link(row) if row else None

    def linked(self, child_id: int) -> Link | None:
        found = self.of(child_id)
        return found if found is not None and found.linked else None

    def all_linked(self) -> list[Link]:
        rows = self.db.query("SELECT * FROM two_homes_links WHERE state = 'linked' ORDER BY id")
        return [self._link(r) for r in rows]

    def sees(self, member: Member, link: Link) -> bool:
        """The link's part is for a guardian here, and for the others once one allows it."""
        return self.children.can_act_for(member.id, link.child_id) or link.house_sees

    def shown_at_home(self, link: Link) -> bool:
        """Whether a screen everyone here sees (the wall) may show it."""
        guardians = {g.id for g in self.children.guardians(link.child_id)}
        adults = {m.id for m in self.store.list_members() if not m.is_child}
        return link.house_sees or adults <= guardians

    def _set(self, link_id: int, **values: Any) -> Link:
        names = ", ".join(f"{name} = ?" for name in values)
        self.db.execute(
            f"UPDATE two_homes_links SET {names} WHERE id = ?", (*values.values(), link_id)
        )
        found = self.get(link_id)
        assert found is not None
        return found

    def _guardians_only(self, actor: Member, child_id: int) -> None:
        if not self.children.can_act_for(actor.id, child_id):
            raise PermissionError(NOT_YOURS)

    def _own(self, actor: Member, link_id: int) -> Link:
        link = self.get(link_id)
        if link is None:
            raise HomesError("That link isn't here any more.")
        self._guardians_only(actor, link.child_id)
        return link

    # ----- making one -------------------------------------------------------------------

    def _clear(self, child_id: int) -> None:
        """A new try takes the place of one that was never linked."""
        if self.linked(child_id) is not None:
            raise HomesError("There's a link already. End it before making another.")
        found = self.of(child_id)
        if found is not None and found.state in ("code", "asked"):
            self._ended(found, tell="end" if found.key else "")

    def new_code(self, actor: Member, child_id: int) -> str:
        """The code to give the other parent, with this Themi's address."""
        self._guardians_only(actor, child_id)
        self._clear(child_id)
        raw = "".join(secrets.choice(ALPHABET) for _ in range(12))
        code = f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"
        now = clock.now()
        self.db.execute(
            "INSERT INTO two_homes_links (child_id, state, code_hash, code_ends, made_by, "
            "made_at) VALUES (?, 'code', ?, ?, ?, ?)",
            (child_id, _hash(code), to_utc_iso(now + CODE_LIFE), actor.id, to_utc_iso(now)),
        )
        self.misses = 0
        return code

    def _about(self, child_id: int) -> dict[str, str]:
        child = self.children.get(child_id)
        return {"name": child.name, "born": child.birth_date.isoformat()}

    def _theirs(self, said: Any) -> bytes:
        """What the other home says of the child, checked and encrypted."""
        try:
            name, born = plain(said["name"]), date.fromisoformat(str(said["born"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise HomesError("The other home didn't say which child.") from exc
        return self.store.cipher.encrypt(json.dumps({"name": name, "born": born.isoformat()}))

    async def enter(self, actor: Member, child_id: int, url: str, code: str) -> Link:
        """The code and address the other parent gave. Only the code goes to that address."""
        self._guardians_only(actor, child_id)
        self._clear(child_id)
        url, me = home_url(url), self.pairing.identity()
        data = {"code": code.strip().upper(), "url": self.services.site_url.rstrip("/")}
        body = signed(me, "hello", "", data)
        answer = await self.send(url, body, WAIT)
        said = checked(answer)
        if answer.get("to") != body["signature"]:
            raise Unreachable("The other home's Themi can't be reached.")
        if problem := said.get("error"):
            raise HomesError(plain(problem, 200))
        theirs, now = self._theirs(said.get("child")), to_utc_iso(clock.now())
        link_id = self.db.execute(
            "INSERT INTO two_homes_links (child_id, state, link_key, their_url, their_sign, "
            "their_child, made_by, made_at, heard_at) VALUES (?, 'asked', ?, ?, ?, ?, ?, ?, ?)",
            (child_id, str(said["link"]), url, str(answer["from"]), theirs, actor.id, now, now),
        )
        found = self.get(link_id)
        assert found is not None
        return found

    def _hello(self, body: dict[str, Any]) -> dict[str, Any]:
        """The other parent entered the code shown here."""
        data, me = checked(body), self.pairing.identity()
        row = self.db.one(
            "SELECT * FROM two_homes_links WHERE state = 'code' AND code_hash = ?",
            (_hash(str(data.get("code", ""))),),
        )
        ends = _when(row["code_ends"]) if row else None
        if row is None or ends is None or ends <= clock.now():
            self.misses += 1
            if self.misses >= MISSES:  # they void every code still showing
                self.db.execute("UPDATE two_homes_links SET state = 'ended' WHERE state = 'code'")
            raise HomesError(BAD_CODE)
        if body["from"] == me.sign_public:
            raise HomesError("That's this Themi's own code. The other home's goes here.")
        url, key = home_url(str(data.get("url", ""))), secrets.token_urlsafe(24)
        self._set(
            row["id"], state="asked", code_hash=None, code_ends=None, link_key=key,
            their_url=url, their_sign=str(body["from"]), heard_at=to_utc_iso(clock.now()),
        )  # fmt: skip
        return {"link": key, "child": self._about(row["child_id"])}

    async def same_child(self, actor: Member, link_id: int, yes: bool) -> Link:
        """ "Is this the same child?" """
        link = self._own(actor, link_id)
        if link.state != "asked" or not link.their_name:
            raise HomesError("There's nothing to answer about that link now.")
        if not yes:
            return await self._end(link)
        link = self._set(link.id, ours_yes=1, tell="yes")
        if link.theirs_yes:
            link = await self._join(link)
        await self.tell(link)
        return self.get(link.id) or link

    async def _join(self, link: Link) -> Link:
        link = self._set(link.id, state="linked", linked_at=to_utc_iso(clock.now()))
        for hook in self.on_linked:
            await hook(link)
        return link

    async def _yes(self, link: Link, data: dict[str, Any]) -> dict[str, Any]:
        """The other home says it's the same child."""
        if link.linked or link.theirs_yes:
            return {}
        link = self._set(link.id, theirs_yes=1, their_child=self._theirs(data.get("child")))
        child = self.children.get(link.child_id)
        if link.ours_yes:
            await self._join(link)
            await self.say(link, f"{child.called} is linked with the other home.")
            return {}
        assert link.their_birth is not None
        born = f"{link.their_birth:%B} {link.their_birth.day}, {link.their_birth.year}"
        await self.say(
            link,
            f"The other home has entered your code for {child.called}. Their child is "
            f"“{link.their_name}”, born {born}. Is this the same child? Nothing crosses until "
            "you say yes.",
            buttons=[
                Button("Yes, the same", KIND, {"link": link.id, "yes": True}),
                Button("No", KIND, {"link": link.id, "yes": False}),
            ],
        )
        return {}

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload = event.button.payload
        try:
            said = self.answered(
                await self.same_child(event.member, int(payload["link"]), bool(payload["yes"]))
            )
        except (HomesError, PermissionError) as exc:
            said = str(exc)
        await self.services.outbox.send(event.member, said, priority=Priority.REPLY, kind=KIND)

    def answered(self, link: Link) -> str:
        name = self.children.get(link.child_id).called
        if link.linked:
            return f"{name} is linked with the other home."
        if link.state == "ended":
            return "Not linked. Nothing was shared."
        return "Okay. It's linked once the other home says yes too."

    # ----- ending it --------------------------------------------------------------------

    async def end(self, actor: Member, link_id: int) -> Link:
        """A guardian here ends it: at once, whether or not the other home can be reached."""
        return await self._end(self._own(actor, link_id), by=actor)

    async def _end(self, link: Link, by: Member | None = None) -> Link:
        if link.state == "ended":
            return link
        was = link
        link = self._ended(link, tell="end" if link.key and link.url else "")
        if was.linked:
            await self._say_ended(link, but=by)
        await self.tell(link)
        return self.get(link.id) or link

    def _ended(self, link: Link, tell: str = "") -> Link:
        return self._set(link.id, state="ended", ended_at=to_utc_iso(clock.now()), tell=tell)

    async def _say_ended(self, link: Link, but: Member | None = None) -> None:
        name = self.children.get(link.child_id).called
        text = f"The link for {name} has ended." if link.linked_at else (
            f"The link for {name} wasn't made. Nothing was shared."
        )  # fmt: skip
        await self.say(link, text, but=but)
        if link.linked_at:
            for hook in self.on_ended:
                await hook(link)

    async def _ended_there(self, link: Link) -> None:
        """The other home ended it: said once, and not who."""
        if link.state != "ended":
            await self._say_ended(self._ended(link))

    async def say(
        self, link: Link, text: str, *, buttons: list[Button] | None = None,
        but: Member | None = None,
    ) -> None:  # fmt: skip
        for guardian in self.children.guardians(link.child_id):
            if but is None or guardian.id != but.id:
                await self.services.outbox.send(
                    guardian, text, priority=Priority.NORMAL, kind=KIND, buttons=buttons or []
                )

    # ----- asking the other home --------------------------------------------------------

    async def ask(self, link: Link, what: str, data: dict[str, Any], wait: float = WAIT) -> dict:
        """The other home's answer; Unreachable without one that's theirs. An ended link says
        so here too."""
        body = signed(self.pairing.identity(), what, link.key, data)
        try:
            async with asyncio.timeout(wait):
                answer = await self.send(link.url, body, wait)
        except TimeoutError as exc:
            raise Unreachable("The other home's Themi can't be reached.") from exc
        try:
            said = checked(answer, link.sign)
        except HomesError as exc:
            raise Unreachable("The other home's Themi can't be reached.") from exc
        if answer.get("to") != body["signature"]:
            raise Unreachable("The other home's Themi can't be reached.")
        self._set(link.id, heard_at=to_utc_iso(clock.now()))
        if said.get("ended"):
            await self._ended_there(self.get(link.id) or link)
            raise Unreachable("The link has ended.")
        if "error" in said:
            raise HomesError(plain(said["error"], 200))
        return said

    async def tell(self, link: Link) -> None:
        """A yes or an end the other home hasn't heard; kept for `tell_due` if it can't be."""
        if not link.tell:
            return
        data = {"child": self._about(link.child_id)} if link.tell == "yes" else {}
        try:
            await self.ask(link, link.tell, data)
        except Unreachable:
            current = self.get(link.id)
            if current is None or current.state != "ended" or link.tell == "end":
                return
        except HomesError as exc:
            log.info("The other home refused a %s: %s", link.tell, exc)
        self.db.execute(
            "UPDATE two_homes_links SET tell = '' WHERE id = ? AND tell = ?", (link.id, link.tell)
        )

    async def tell_due(self) -> None:
        """An end is tried for a month: that Themi may be gone for good."""
        rows = self.db.query(
            "SELECT id FROM two_homes_links WHERE tell != '' AND (ended_at IS NULL OR "
            "ended_at > ?) ORDER BY id",
            (to_utc_iso(clock.now() - TELL_FOR),),
        )
        for row in rows:
            link = self.get(row["id"])
            if link is not None:
                await self.tell(link)

    # ----- answering it -----------------------------------------------------------------

    async def answer(self, body: Any) -> dict[str, Any]:
        """A message from another Themi, answered and signed. HomesError when it isn't one of
        a home that's linked here: nothing is said back but that."""
        if isinstance(body, dict) and body.get("what") == "hello":
            try:
                said = self._hello(body)
            except HomesError as exc:
                said = {"error": str(exc)}
            return signed(self.pairing.identity(), "answer", "", said, str(body.get("signature")))
        key = str(body.get("link", "")) if isinstance(body, dict) else ""
        row = self.db.one("SELECT * FROM two_homes_links WHERE link_key = ?", (key,))
        if not key or row is None:
            raise HomesError("There's no such link here.")
        link = self._link(row)
        data = checked(body, link.sign)
        link = self._set(link.id, heard_at=to_utc_iso(clock.now()))
        try:
            said = await self._answer(link, str(body.get("what")), data)
        except HomesError as exc:
            said = {"error": str(exc)}
        return signed(self.pairing.identity(), "answer", key, said, str(body["signature"]))

    async def _answer(self, link: Link, what: str, data: dict[str, Any]) -> dict[str, Any]:
        if what == "end":
            await self._ended_there(link)
            return {}
        if link.state == "ended":
            return {"ended": True}
        if what == "yes":
            return await self._yes(link, data)
        found = self.answers.get(what)
        if found is None or not link.linked:
            raise HomesError("A child's link doesn't share that.")
        return await found(link, data)

    # ----- what a parent adds -----------------------------------------------------------

    def share(self, actor: Member, link_id: int, chosen: set[str], house_sees: bool) -> Link:
        link = self._own(actor, link_id)
        kept = sorted(chosen & {m.id for m in self.more})
        return self._set(link.id, shares=json.dumps(kept), house_sees=int(house_sees))

    async def say_more(self, link: Link, data: dict[str, Any]) -> dict[str, Any]:
        """What a guardian here has added, as it is now."""
        child = self.children.get(link.child_id)
        return {
            "more": [
                {"id": m.id, "lines": m.says(child)[:40]}
                for m in self.more
                if m.says is not None and m.id in link.shares
            ]
        }

    async def their_more(self, link: Link) -> list[tuple[str, list[str]]]:
        """What the other home has added, by title: asked for now, else as last heard."""
        row = self.db.one("SELECT their_more FROM two_homes_links WHERE id = ?", (link.id,))
        kept: list[Any] = []
        if row and row["their_more"]:
            kept = json.loads(self.store.cipher.decrypt(row["their_more"]).reveal())
        if link.linked:
            try:
                said = (await self.ask(link, "more", {}, wait=5)).get("more")
                kept = said if isinstance(said, list) else []
                self._set(link.id, their_more=self.store.cipher.encrypt(json.dumps(kept)))
            except HomesError:
                pass  # as last heard
        titles = {m.id: m.title for m in self.more}
        return [
            (titles[part["id"]], [plain(line, 200) for line in part.get("lines", [])[:40]])
            for part in kept
            if isinstance(part, dict) and part.get("id") in titles
        ]


class TwoHomesModule(Module):
    """HH15: a child linked between two homes, each with a Themi of its own."""

    name = NAME
    title = "Two homes"
    group = CHILDREN
    preferences = TwoHomesPreferences  # HH18
    tool_groups = (TWO_HOMES,)
    icon = icons.LINK
    summary = (
        "Links a child with their other home's Themi: their schedule, medicines and allergies, "
        "and nothing about either home."
    )
    outside = Outside("the other home's Themi")
    sample = (
        Said("whose day is Friday?", me=True),
        Said("Friday is at the other home, from 5:00 pm at the school gate."),
        Said("they had Tylenol at the other home at 2", me=True),
        Said("Written down: Tylenol at 2:00 pm, at the other home."),
    )
    aliases = ("separated", "divorced", "co-parent", "custody", "other parent", "other home")
    cost = "Free"
    # MG2's keys sign what crosses; the doses and medicines are Baby's, for any age
    requires = ("children", "account_migration", "children_baby")
    # their schedule: daycare, activities, the calendar; and where it's shown
    optional = (
        "children_little", "children_school", "children_milestones", "calendar", "day_summary",
        "travel",
    )  # fmt: skip
    message_kinds = (
        MessageKind(KIND, "neither", private=True),
        MessageKind(DOSES, "neither", as_written=True, private=True),  # HH17
        MessageKind(
            DAYS,
            "receptivity",
            held_by=("break", "cooking", "body_double", "burnout"),
            private=True,
        ),  # HH18
        MessageKind(
            SCHEDULE,
            "receptivity",
            held_by=("break", "cooking", "body_double", "burnout"),
            private=True,
        ),
        MessageKind(HANDOVER, "neither", timing="at_once", private=True),  # HH20
    )
    migrations = Path(__file__).parent / "two_homes_schema"
    ownership = own.tables(
        {
            "two_homes_links": own.HOUSEHOLD,
            "two_homes_changes": own.HOUSEHOLD,  # HH16
            "two_homes_medicines": own.HOUSEHOLD,
            "two_homes_allergies": own.HOUSEHOLD,
            "two_homes_days": own.HOUSEHOLD,  # HH18
            "two_homes_entries": own.HOUSEHOLD,
            "two_homes_along": own.HOUSEHOLD,  # HH20
            "two_homes_handovers": own.HOUSEHOLD,
            "two_homes_cards": own.HOUSEHOLD,  # HH22
        }
    )

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.two_homes_card import OtherCards
        from themi_home.two_homes_days import WhoseDays
        from themi_home.two_homes_doses import DosesElsewhere
        from themi_home.two_homes_entries import Schedule
        from themi_home.two_homes_handover import Handovers
        from themi_home.two_homes_more import extras
        from themi_home.two_homes_record import Record
        from themi_home.two_homes_talk import given_elsewhere, whose_days
        from themi_home.web import two_homes_days_pages, two_homes_pages

        services = ctx.services
        children = services.get(keys.children)
        homes = ctx.provide(TwoHomes(services, services.get(keys.pairing), children))
        homes.more.extend(extras(services))
        homes.answers["more"] = homes.say_more
        logs, medicines = services.get(keys.baby_logs), services.get(keys.child_medicines)
        homes.record = Record(homes, logs, medicines, ctx.scheduler)  # HH16
        homes.record.install()
        homes.doses = medicines.elsewhere = DosesElsewhere(homes)  # HH17
        services.get(keys.sitter_links).more_allergies.append(homes.record.allergy_words)
        ctx.periodic("two_homes.sync", timedelta(minutes=5), homes.record.sync_all)
        homes.days = WhoseDays(homes)  # HH18
        homes.days.install()
        homes.schedule = Schedule(homes, homes.days)
        homes.schedule.install()
        homes.handovers = Handovers(homes, homes.days, medicines)  # HH20
        homes.cards = OtherCards(
            homes, homes.days, homes.schedule, homes.handovers, homes.doses, medicines
        )
        # HH19: what waits while a child's away asks these
        children.elsewhere = lambda child_id, at: not homes.days.is_here(child_id, at)
        logs.days_away = homes.days.away_spans
        ctx.button(DAYS, homes.days.on_button)
        ctx.button(SCHEDULE, homes.schedule.on_button)
        ctx.periodic("two_homes.schedule", timedelta(minutes=15), homes.schedule.gather_all)
        ctx.periodic("two_homes.handovers", timedelta(minutes=5), homes.handovers.send_due)
        services.energy.add_condition("child_here", homes.days.child_here, None)
        if (summary := services.maybe(keys.day_summary)) is not None:
            summary.more.append(homes.schedule.for_day)
        if (morning := services.maybe(keys.morning)) is not None:
            morning.blocks.append(homes.days.morning_block)
        for each in (whose_days, given_elsewhere):
            ctx.tool(each)
        ctx.web(two_homes_days_pages.routes)
        ctx.wall(two_homes_days_pages.wall_part(homes))
        children.links.append(
            lambda child: [
                ("Her other home", f"{PAGE}?child={child.id}"),
                ("Whose days", f"{DAYS_PAGE}?child={child.id}"),
            ]
        )
        children.keeps_if(
            NAME, "that you're linked with your other home",
            "SELECT 1 FROM two_homes_links WHERE child_id = ? AND linked_at IS NOT NULL",
        )  # fmt: skip
        ctx.button(KIND, homes.on_button)
        ctx.periodic("two_homes.tell", timedelta(minutes=5), homes.tell_due)
        ctx.web(two_homes_pages.routes)


__all__ = ["NAME", "Link", "More", "TwoHomes", "TwoHomesModule"]
