"""MV2: an event moved to another calendar from its card on the wall (the Move Events Plan's
"What the family sees").

The card offers Move to another calendar beside Send to <person>'s phone, or says in one
line why it can't move. The picker lists every calendar Themi can write to: "Here now" for
the one it's on, the row it would show in, "Not shown on the wall" for one hidden there
(F55f), and "Guests get a new invite" when moving there means that. A repeating event asks
which first. A move needs no confirm: the card comes back in the new calendar's colour with
Undo, while it's open.

Who it's staged as: the person signed in, on a phone; on a frame, the person whose calendar
it's read from, with the frame's name for the audit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from themi.accounts.at_home import at_home
from themi.calendars import MAIN
from themi_home import keys
from themi_home.wall_calendars import WallCalendars, label

if TYPE_CHECKING:
    from themi.accounts import Member
    from themi_google.calendar_moves import CalendarMoves, Moved, Where
    from themi_home.wall_view import WallEvent
    from themi_home.wall_views import WallViews

FAMILY_NAME = "The family calendar"
EVERY = {"WEEKLY": "", "DAILY": "days"}  # WEEKLY: the event's weekday, said as "Fridays"
# F102a: the kinds Google won't move (birthdays aside), as said
SPECIAL = {
    "focusTime": "focus time",
    "outOfOffice": "out-of-office time",
    "workingLocation": "a working location",
}
GMAIL = (
    "Gmail added this one, so it moves as a copy, and Gmail won't update the copy if the "
    "booking changes."
)


# IN6b: why an event can't go to (or from) a calendar at another service
CROSS_GUESTS = (
    "It has guests, and moving it there would send them new invitations from another calendar. "
    "It stays where it is."
)


@dataclass(frozen=True)
class MoveRow:
    key: str  # `Where.key`
    name: str  # "Erin's calendar", "The family calendar", "Erin's Work"
    line: str  # "Here now", "Shows in Erin's row" ...
    here: bool
    tone: str


@dataclass(frozen=True)
class MovePicker:
    title: str
    tone: str
    ref: str  # the event's view address
    step: str  # "pick" (which calendar), "which" (a repeating event: which ones), "why"
    rows: tuple[MoveRow, ...] = ()
    why: str = ""  # why it can't move after all (an invite someone else sent)
    to: str = ""  # "which": the calendar picked, and its name in a sentence
    to_name: str = ""
    from_name: str = ""
    others: str = ""  # "Fridays": the other instances, in "The other Fridays stay on ..."
    repeating: bool = False
    gmail: bool = False  # F102a: it moves as a copy, which Gmail won't update
    one_only: bool = False  # IN6b: "which": to another service, never this and the ones after
    whole: bool = False  # IN9d: there, all of them can go

    @property
    def parts(self) -> tuple[str, ...]:
        """Which ones of a repeating event can go."""
        if not self.one_only:
            return ("this", "following")
        return ("this", "series") if self.whole else ("this",)

    @property
    def gmail_line(self) -> str:
        return GMAIL if self.gmail else ""


class WallMoves:
    def __init__(self, views: WallViews) -> None:
        self.views = views
        self.services = views.services

    @property
    def moves(self) -> CalendarMoves | None:
        return self.services.maybe(keys.calendar_moves)

    # ----- on the card ---------------------------------------------------------------------

    def offered(self, event: WallEvent, by: Member | None) -> tuple[bool, str]:
        """Whether the card offers Move, and if not and it's for a reason worth saying, why
        (one sentence). Without the module: neither."""
        moves = self.moves
        if moves is None or not event.event_id:
            return False, ""
        entry = event.entry
        source = entry.source if entry is not None else None
        why = moves.why_not(event.member_id, event.calendar_id, event.event_id, source,
                            private=event.private, by=by)  # fmt: skip
        if not why:
            return True, ""
        return False, self._why(why, event, entry)

    def _why(self, why: str, event: WallEvent, entry: Any) -> str:
        names = {m.id: m.name for m in self.views.view.people()}
        owner = names.get(event.member_id, "")
        if why == "copy":
            source = self._copied_from(event, entry)
            where = f"from {source}" if source else "from another calendar"
            return (
                f"Themi copied this {where}. A copy follows its original, so it moves only "
                "when the original does."
            )
        if why == "kept":
            mark = str(getattr(entry, "source", "") or "")
            what = "the task" if mark.startswith("task") else "something else it looks after"
            return f"Themi keeps this in step with {what}, so it stays where it is."
        if why == "private":
            return f"This one's private. It can be moved from {owner}'s phone."
        return f"Themi can only read {self.calendar_name(event)}."

    def _copied_from(self, event: WallEvent, entry: Any) -> str:
        original = str(getattr(entry, "copy_of", "") or "")
        if not original:
            return ""
        day = event.start.date()
        found = next((e for e in self.views.view.events(day) if e.event_id == original), None)
        if found is None:
            return ""
        return phrase(self.calendar_name(found))

    def calendar_name(self, event: WallEvent) -> str:
        """The calendar an event is read from, as the wall names it."""
        known = WallCalendars(self.services.store.db).known(self.views.view.people())
        found = known.get(event.calendar_id)
        if event.row == "family":
            return found.name if found is not None and found.member_id is None else self.shared
        names = {m.id: m.name for m in self.views.view.people()}
        person = names.get(event.member_id, "")
        if found is None or found.name == person or event.calendar_id == "primary":
            return f"{person}'s calendar"  # "primary": everyone's own is called that
        return found.name

    # ----- the picker ----------------------------------------------------------------------

    async def picker(self, event: WallEvent, by: Member | None, to: str = "") -> MovePicker | None:
        """Which calendar (or, with `to`, which ones of a repeating event), or why it can't
        move after all. None when it can't move at all."""
        moves = self.moves
        can, _ = self.offered(event, by)
        if moves is None or not can:
            return None
        details = await moves.details(event.member_id, event.calendar_id, event.event_id)
        title, tone, ref = event.title, event.tone, event.ref
        if details.invite:
            why = "Someone else sent this invite, so only they can move it."
            return MovePicker(title, tone, ref, "why", why=why)
        special = self._special(event, details.kind)
        if special:
            return MovePicker(title, tone, ref, "why", why=special)
        gmail = details.kind == "fromGmail"
        wheres = moves.where_to(event.member_id, event.calendar_id, event.event_id)
        rows = tuple(self._row(w, details.guests) for w in wheres)
        here = next((r for r in rows if r.here), None)
        from_name = phrase(here.name) if here is not None else phrase(self.calendar_name(event))
        repeating = bool(details.repeats)
        others = self._others(event, details.repeats)
        target = next((r for r in rows if r.key == to and not r.here), None)
        crosses = {w.key for w in wheres if w.crosses}
        whole = {w.key for w in wheres if w.series}
        if target is not None and target.key in crosses and details.guests:
            return MovePicker(title, tone, ref, "why", why=CROSS_GUESTS)
        if repeating and target is not None:
            return MovePicker(title, tone, ref, "which", to=target.key, to_name=phrase(target.name),
                              from_name=from_name, others=others, repeating=True,
                              gmail=gmail, one_only=target.key in crosses,
                              whole=target.key in whole)  # fmt: skip
        here_first = sorted(rows, key=lambda r: (not r.here, r.name != self.shared, r.name))
        return MovePicker(title, tone, ref, "pick", tuple(here_first), from_name=from_name,
                          others=others, repeating=repeating, gmail=gmail)  # fmt: skip

    def _special(self, event: WallEvent, kind: str) -> str:
        """F102a: why an event of a kind Google won't move stays, or "" for one it can."""
        if kind == "birthday":
            return "Google adds birthdays from contacts, so this one stays where it is."
        what = SPECIAL.get(kind)
        if what is None:
            return ""
        names = {m.id: m.name for m in self.views.view.people()}
        owner = names.get(event.member_id, "")
        whose = f"{owner}'s own calendar" if owner else "its own calendar"
        return f"Google keeps {what} on {whose}, so it stays there."

    def _row(self, where: Where, guests: int) -> MoveRow:
        view = self.views.view
        people = {m.id: m for m in view.people()}
        owner = people.get(where.member_id)
        name = self._name(where, owner)
        hidden = where.calendar_id in WallCalendars(self.services.store.db).hidden()
        if where.here:
            line = "Here now"
        elif hidden:
            line = "Not shown on the wall"
        elif where.family or owner is None:
            line = at_home(self.services.store, "Shows in the Family row, for everyone")
        else:
            line = f"Shows in {owner.name}'s row"
        if guests and where.crosses and not where.here:
            line += " · Not for one with guests"
        elif guests and not where.same_account and not where.here:
            line += " · Guests get a new invite"
        tone = view.together_tone() if where.family or owner is None else view.tone_of(owner)
        return MoveRow(where.key, name, line, where.here, tone)

    @property
    def shared(self) -> str:
        """What the calendar for everyone is called."""
        return at_home(self.services.store, FAMILY_NAME)

    def _name(self, where: Where, owner: Member | None) -> str:
        if where.family or owner is None:
            return self.shared
        if where.service and where.calendar_id == MAIN:
            return f"{owner.name}'s {where.service} calendar"
        named = label(owner.name, where.name, where.address)
        return f"{owner.name}'s calendar" if named == owner.name else named

    @staticmethod
    def _others(event: WallEvent, repeats: str) -> str:
        if repeats == "WEEKLY":
            return f"{event.start:%A}s"
        return EVERY.get(repeats) or "times"

    # ----- moving --------------------------------------------------------------------------

    async def move(
        self, event: WallEvent, to: str, part: str, by: Member, frame: str
    ) -> tuple[Moved | None, str, str]:
        """The move, what the card says after it ("Moved to the family calendar."), and the
        calendar's name it left (for Undo's words)."""
        moves = self.moves
        picker = await self.picker(event, by if not frame else None, to)
        if picker is not None and picker.why == CROSS_GUESTS:
            return None, CROSS_GUESTS, ""
        if moves is None or picker is None or picker.step == "why":
            return None, "", ""
        rows = picker.rows or tuple(
            self._row(w, 0)
            for w in moves.where_to(event.member_id, event.calendar_id, event.event_id)
        )
        target = next((r for r in rows if r.key == to and not r.here), None)
        if target is None:
            return None, "", picker.from_name
        if not picker.repeating:
            part = "one"
        elif part not in picker.parts:
            return None, "", picker.from_name
        crosses = any(
            w.key == to and w.crosses
            for w in moves.where_to(event.member_id, event.calendar_id, event.event_id)
        )
        who = "The other calendar" if crosses else "Google"
        moved = await moves.move(event.member_id, event.calendar_id, event.event_id, to, part,
                                 by, title=event.title, from_wall=frame)  # fmt: skip
        if moved is None:
            return (
                None,
                (f"{who} didn't take that move, so it's still on {picker.from_name}."),
                picker.from_name,
            )
        where = phrase(target.name)
        if moved.part == "this":
            others, home = picker.others, picker.from_name
            said = f"This one moved to {where}. The other {others} stay on {home}."
        elif moved.part == "following" and picker.repeating:
            said = f"Moved to {where}, this one and every one after."
        elif moved.part == "series":
            said = f"Moved to {where}, all of them."
        else:
            said = f"Moved to {where}."
        return moved, said, picker.from_name

    async def undo(self, move_id: int, by: Member, frame: str) -> Moved | None:
        moves = self.moves
        if moves is None:
            return None
        return await moves.undo(move_id, by, from_wall=frame)

    async def find(self, event_id: str, day: date) -> WallEvent | None:
        """An event on the wall by its id, whoever reads it (after a move, its new place)."""
        found = (await self.views.view.range_events(day, day))[day]
        return next((e for e in found if e.event_id == event_id), None)


def phrase(name: str) -> str:
    """A calendar's name inside a sentence: "the family calendar", "Erin's calendar"."""
    return f"the{name[3:]}" if name in (FAMILY_NAME, "The shared calendar") else name
