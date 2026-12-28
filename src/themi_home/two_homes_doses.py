"""HH17 (Themi Two Homes Plan, "Doses"): the double-dose guard across a child's two homes.

Before a dose is logged or a reminder is sent, the other home is asked for its latest doses, for
30 seconds at most. A dose there counts here. When it can't be asked, that's said, with when it
was last heard from: never assumed not given, and never a refusal to write down what happened.

Two doses found too close together afterwards: the guardians in each home are told at once, with
both times and who to call. Each home finds them for itself, from the same two doses.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from themi import clock
from themi.channels.outbox import Priority
from themi_home.baby import OTHER_HOME, ChildLog, at_words, clock_words, length_words
from themi_home.baby_doses import same_medicine
from themi_home.two_homes import DOSES, TwoHomes
from themi_home.two_homes_record import ALONE, every_words

GOOD_FOR = timedelta(minutes=2)  # an answer covers the question and the tap after it
TELL_WITHIN = timedelta(hours=48)  # older than this, a call wouldn't help: the log has it


class DosesElsewhere:
    """`ChildMedicines.elsewhere`."""

    def __init__(self, homes: TwoHomes) -> None:
        self.homes = homes
        self.record = homes.record
        self.medicines = homes.record.medicines
        self.logs = homes.record.logs
        self._heard: dict[int, datetime] = {}
        homes.record.on_their_dose.append(lambda link, dose: self._check(link.child_id, dose))
        homes.record.after_taking_in.append(self.tell)
        self._found: list[tuple[int, str]] = []

    async def hear(self, child_id: int) -> None:
        link = self.homes.linked(child_id)
        if link is None:
            return
        if await self.record.sync(link):
            self._heard[link.id] = clock.now()
        else:
            self._heard.pop(link.id, None)

    def caution(self, child_id: int, name: str) -> str:
        if self.record.kept_alone(child_id, name):
            return ALONE
        link = self.homes.linked(child_id)
        if link is None:
            return ""
        said = []
        heard = self._heard.get(link.id)
        if heard is None or clock.now() - heard > GOOD_FOR:
            last = link.heard_at or link.linked_at
            assert last is not None
            when = clock_words(last, clock.now(), self.logs.tz())
            when = when if " at " in when else f"at {when}"
            said.append(
                f"I can't check with the other home. The last I heard from them was {when}. Ask "
                "them before giving another."
            )
        if (both := self.record.intervals(child_id, name)) is not None:
            ours, theirs = both
            said.append(
                f"The homes differ on {name}: {every_words(ours)} here, {every_words(theirs)} "
                "at the other home. The label, the pharmacist or the doctor can say which."
            )
        return " ".join(said)

    def longest(self, child_id: int, name: str) -> timedelta | None:
        both = self.record.intervals(child_id, name)
        hours = max((h for h in both or () if h), default=None)
        return timedelta(hours=hours) if hours else None

    def reminded_there(self, child_id: int, at: datetime) -> bool:
        return self.homes.days.reminded_there(child_id, at)

    # ----- a home with no Themi (HH22) ----------------------------------------------------

    async def given_there(self, child_id: int, name: str, dose: str, at: datetime) -> ChildLog:
        """A dose given at a home with no Themi: as they logged it on their page, or as a
        guardian here heard it."""
        details = {"medicine": name, "dose": dose}
        entry = self.logs.log(child_id, "dose", details, at=at, by_name=OTHER_HOME)
        self._check(child_id, entry)
        await self.tell()
        return entry

    # ----- two doses, found afterwards ----------------------------------------------------

    def _check(self, child_id: int, theirs: ChildLog) -> None:
        """A dose the other home gave, against ours."""
        if clock.now() - theirs.at > TELL_WITHIN:
            return
        name = theirs.details.get("medicine", "")
        apart = self.medicines.guard(child_id, name)
        close = [
            d
            for d in self.logs.between(child_id, theirs.at - apart, theirs.at + apart)
            if d.kind == "dose"
            and not d.elsewhere
            and abs(d.at - theirs.at) < apart
            and same_medicine(d.details.get("medicine", ""), name)
        ]
        if not close:
            return
        ours = min(close, key=lambda d: abs(d.at - theirs.at))
        self._found.append((child_id, self._words(child_id, name, ours, theirs)))

    def _words(self, child_id: int, name: str, ours: ChildLog, theirs: ChildLog) -> str:
        now, zone = clock.now(), self.logs.tz()
        child = self.homes.children.get(child_id)
        linked = self.homes.linked(child_id) is not None
        return (
            f"{child.called} may have had two doses of {name} too close together: "
            f"{at_words(ours.at, now, zone)} here, and {at_words(theirs.at, now, zone)} at the "
            f"other home, {length_words(abs(ours.at - theirs.at))} apart. Call your pharmacist or "
            f"{child.called}'s doctor now, and tell them both times. "
            + ("The other home is told too." if linked else "Tell the other home too.")
        )

    async def tell(self) -> None:
        found, self._found = self._found, []
        for child_id, text in found:
            for guardian in self.homes.children.guardians(child_id):
                await self.homes.services.outbox.send(
                    guardian, text, priority=Priority.URGENT, kind=DOSES
                )
