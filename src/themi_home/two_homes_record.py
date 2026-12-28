"""HH16 (Themi Two Homes Plan, "Keeping two copies"): the medicines, doses and allergies both
homes keep, each in full, so a lost connection never empties a page.

Each home numbers its changes and sends them in order; the other says how many it has, so one
that's missing is sent again. Which change wins:

- Doses: nothing is overwritten. The other home's go in the child's own log, marked as given
  there, so whatever counts doses counts them.
- Medicines: the newest shows in both homes, with the one before it until a guardian in each
  has seen it.
- The interval: while the homes differ both are kept, and Themi asks before each dose, until a
  guardian in each home agrees one (Michael, 2026-12-28).
- Allergies: adding one counts at once. Taking one away needs a guardian in each home.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from themi import clock
from themi.accounts import Child, Member
from themi.accounts.household import HouseholdSettings
from themi.core.wording import name_key
from themi.localtime import to_utc_iso
from themi.scheduler import Scheduler
from themi_home.baby import OTHER_HOME, BabyLogs, BabySettings, ChildLog
from themi_home.baby_doses import ChildMedicines, Medicine, same_medicine, saved_words
from themi_home.little import LittleSettings
from themi_home.school import SchoolSettings
from themi_home.two_homes import Link, TwoHomes
from themi_home.two_homes_more import NAMES
from themi_home.two_homes_wire import WAIT, HomesError, plain

log = logging.getLogger(__name__)

JOB = "two_homes.sync"
ALONE = "Doses given at the other home won't be known here any more."
BATCH = 100
UNREADABLE = (AttributeError, KeyError, TypeError, ValueError)
DOSES_FROM = timedelta(days=30)  # what a new link starts with
NONE_KNOWN = re.compile(r"^(?:no|none|nil|n/?a|nka|nkda|not any)\b", re.IGNORECASE)
ALLERGIES: dict[str, type[HouseholdSettings]] = {
    "baby": BabySettings, "little": LittleSettings, "school": SchoolSettings,
}  # fmt: skip


@dataclass(frozen=True)
class Shared:
    """A medicine both homes keep, as it stands here."""

    id: int
    name: str
    medicine: Medicine | None  # None: stopped, or finished
    ours: float | None
    theirs: float | None
    differ: bool  # the homes' intervals
    earlier: str  # the version before the newest, while it's still to be seen
    seen_here: bool


@dataclass(frozen=True)
class Allergy:
    id: int
    words: str
    gone_here: bool  # taken away here, and still counting
    gone_there: bool


def every_words(hours: float | None) -> str:
    return f"every {hours:g} hours" if hours else "no set time between doses"


def _hours(value: Any) -> float | None:
    return float(value) if value and 0 < float(value) <= 24 * 60 else None


class Record:
    """The shared record of every linked child (`TwoHomes.record`)."""

    def __init__(
        self, homes: TwoHomes, logs: BabyLogs, medicines: ChildMedicines, scheduler: Scheduler
    ) -> None:
        self.homes = homes
        self.logs = logs
        self.medicines = medicines
        self.scheduler = scheduler
        self.on_their_dose: list[Callable[[Link, ChildLog], None]] = []  # HH17
        self.after_taking_in: list[Callable[[], Awaitable[None]]] = []
        self.db = homes.db
        self.cipher = homes.store.cipher
        # The rest of the record's kinds (HH18's days): what a change of one does here,
        # giving the line its guardians are told, or "".
        self.kinds: dict[str, Callable[[Link, dict[str, Any], str], str]] = {
            "dose": self._their_dose,
            "medicine": self._their_medicine,
            "interval": self._their_interval,
            "seen": self._their_seen,
            "allergy": self._their_allergy,
            "allergy_gone": self._their_allergy_gone,
            "allergy_kept": self._their_allergy_kept,
        }

    def install(self) -> None:
        self.homes.answers["changes"] = self._answer
        self.homes.on_linked.append(self._start)
        self.homes.on_ended.append(self._stop)
        self.logs.on_dose.append(self._our_dose)
        self.medicines.on_change.append(self._our_medicine)
        self.scheduler.handler(JOB, prompt=True)(self._job)

    def _seal(self, value: Any) -> bytes:
        return self.cipher.encrypt(json.dumps(value))

    def _open(self, sealed: Any) -> Any:
        return json.loads(self.cipher.decrypt(sealed).reveal())

    # ----- sending and taking in --------------------------------------------------------

    def note(self, link: Link, what: str, body: dict[str, Any], at: datetime | None = None) -> None:
        """A change made here: kept, numbered, and sent as soon as it can be."""
        with self.db.transaction():
            last = self.db.one(
                "SELECT max(coalesce((SELECT max(seq) FROM two_homes_changes WHERE link_id = ?), "
                "0), ours_heard) AS seq FROM two_homes_links WHERE id = ?",
                (link.id, link.id),
            )
            assert last is not None
            self.db.execute(
                "INSERT INTO two_homes_changes (link_id, seq, uid, what, body, made_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    link.id,
                    last["seq"] + 1,
                    secrets.token_hex(8),
                    what,
                    self._seal(body),
                    to_utc_iso(at or clock.now()),
                ),
            )  # fmt: skip
        self.scheduler.enqueue(JOB, {"link": link.id}, dedupe_key=f"{JOB}:{link.id}")

    async def _job(self, payload: dict[str, Any]) -> None:
        link = self.homes.get(int(payload["link"]))
        if link is not None:
            await self.sync(link)

    def _after(self, link: Link, seq: int) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT * FROM two_homes_changes WHERE link_id = ? AND seq > ? ORDER BY seq LIMIT ?",
            (link.id, seq, BATCH),
        )
        before = self.db.one(  # each names the one before it, so none is taken out of turn
            "SELECT coalesce((SELECT uid FROM two_homes_changes WHERE link_id = l.id AND "
            "seq = ?), CASE WHEN l.ours_heard = ? THEN l.ours_last ELSE '' END) AS uid "
            "FROM two_homes_links l WHERE l.id = ?",
            (seq, seq, link.id),
        )
        chain = [before["uid"] if before else "", *(r["uid"] for r in rows)]
        return [
            {"seq": r["seq"], "uid": r["uid"], "after": chain[i], "what": r["what"],
             "at": r["made_at"], "body": self._open(r["body"])}
            for i, r in enumerate(rows)
        ]  # fmt: skip

    def _counts(self, link: Link) -> tuple[int, int]:
        """(how many of ours they have, how many of theirs we have)."""
        row = self.db.one(
            "SELECT ours_heard, theirs_count FROM two_homes_links WHERE id = ?", (link.id,)
        )
        assert row is not None
        return row["ours_heard"], row["theirs_count"]

    def _have(self, link: Link) -> dict[str, Any]:
        row = self.db.one(
            "SELECT theirs_count, theirs_last FROM two_homes_links WHERE id = ?", (link.id,)
        )
        assert row is not None
        return {"have": row["theirs_count"], "last": row["theirs_last"]}

    def _heard(self, link: Link, have: int, last: str) -> None:
        """The other home has this many of ours, the last of them that one. If ours with that
        number is another, this Themi was put back from an older copy: what it made since is
        numbered on from theirs, or they'd take it for what they have."""
        before, _ = self._counts(link)
        with self.db.transaction():
            row = self.db.one(
                "SELECT uid FROM two_homes_changes WHERE link_id = ? AND seq = ?", (link.id, have)
            )
            if have > before and (row is None or row["uid"] != last):
                for sql in (  # by way of negatives: no two may have one number on the way
                    "UPDATE two_homes_changes SET seq = -(seq + ?) WHERE link_id = ? AND seq > ?",
                    "UPDATE two_homes_changes SET seq = -seq WHERE link_id = ? AND seq < 0",
                ):
                    values = (have - before, link.id, before) if "?)" in sql else (link.id,)
                    self.db.execute(sql, values)
            self.db.execute(
                "UPDATE two_homes_links SET ours_heard = ?, ours_last = ? WHERE id = ?",
                (have, last, link.id),
            )

    async def sync(self, link: Link, wait: float = WAIT) -> bool:
        """Send what they lack and take in what we do. False when they can't be reached."""
        for _ in range(100):
            if not link.linked:
                return False
            ours, theirs = self._counts(link)
            sent = self._after(link, ours)
            try:
                said = await self.homes.ask(
                    link, "changes", {**self._have(link), "changes": sent}, wait
                )
                self._heard(link, int(said["have"]), str(said["last"]))
                await self._take_in(link, said["changes"])
            except (HomesError, *UNREADABLE) as exc:
                log.info("The two homes' record isn't in step: %s", exc)
                return False
            now = self._counts(link)
            if not self._after(link, now[0]) and len(said["changes"]) < BATCH:
                if now[1] != theirs:  # so they know we have them
                    continue
                return True
        return False

    async def sync_all(self) -> None:
        """The periodic job: whatever couldn't be sent, and what the other home has."""
        for link in self.homes.all_linked():
            self.from_settings(link)
            await self.sync(link)

    async def _answer(self, link: Link, data: dict[str, Any]) -> dict[str, Any]:
        try:
            self._heard(link, int(data["have"]), str(data["last"]))
            await self._take_in(link, data["changes"])
        except UNREADABLE as exc:
            raise HomesError("That isn't the record's.") from exc
        return {**self._have(link), "changes": self._after(link, self._counts(link)[0])}

    async def _take_in(self, link: Link, changes: list[dict[str, Any]]) -> None:
        told: list[str] = []
        for change in changes:
            has, seq = self._have(link), int(change["seq"])
            if seq <= has["have"]:
                continue  # we have it
            if seq != has["have"] + 1 or change["after"] != has["last"]:
                break  # one's missing: they send from there, as we say how many we have
            with self.db.transaction():
                self.db.execute(
                    "UPDATE two_homes_links SET theirs_count = ?, theirs_last = ? WHERE id = ?",
                    (seq, str(change["uid"]), link.id),
                )
                kind = self.kinds.get(str(change["what"]))
                try:
                    said = kind(link, change["body"], str(change["at"])) if kind else ""
                except UNREADABLE:
                    log.warning("A change from the other home couldn't be read: %s", change["what"])
                    said = ""
            if said and said not in told:
                told.append(said)
        for hook in self.after_taking_in:
            await hook()
        if told:
            child = self.homes.children.get(link.child_id)
            lines = "\n".join(f"- {line}" for line in told)
            await self.homes.say(link, f"From {child.called}'s other home:\n{lines}")

    # ----- a link made, a link ended ----------------------------------------------------

    async def _start(self, link: Link) -> None:
        """What each home knows, to the other."""
        for medicine in self.medicines.active(link.child_id):
            self._our_medicine(medicine, False)
        now = clock.now()
        for entry in self.logs.between(link.child_id, now - DOSES_FROM, now + timedelta(seconds=1)):
            if entry.kind == "dose" and not entry.elsewhere:
                self._our_dose(entry)
        for words in self._kept_before(link):
            self._add(link, words)
        self.from_settings(link)

    def _kept_before(self, link: Link) -> list[str]:
        """The allergies kept from a link that ended."""
        rows = self.db.query(
            "SELECT a.* FROM two_homes_allergies a JOIN two_homes_links l ON l.id = a.link_id "
            "WHERE l.child_id = ? AND l.id != ? AND a.gone_here = 0 ORDER BY a.id",
            (link.child_id, link.id),
        )
        return [self._open(r["words"]) for r in rows]

    async def _stop(self, link: Link) -> None:
        """Each copy is that home's own now: its own interval, where it had said one. The part
        that matters is said in both homes while a medicine is still being given."""
        if self.medicines.active(link.child_id):
            await self.homes.say(link, ALONE)
        for row in self._rows(link):
            if row["ours_said"] and row["theirs_said"] and row["medicine_id"]:
                self.medicines.set_interval(row["medicine_id"], row["ours_every"])
        self.db.execute(
            "UPDATE two_homes_medicines SET theirs_said = 0, earlier = NULL WHERE link_id = ?",
            (link.id,),
        )

    # ----- doses ------------------------------------------------------------------------

    def _our_dose(self, entry: ChildLog) -> None:
        link = self.homes.linked(entry.child_id)
        if link is None:
            return
        body = {
            "medicine": entry.details.get("medicine", ""), "dose": entry.details.get("dose", ""),
            "at": to_utc_iso(entry.at), "by": entry.by_name if NAMES in link.shares else "",
        }  # fmt: skip
        self.note(link, "dose", body)

    def _their_dose(self, link: Link, body: dict[str, Any], at: str) -> str:
        given = datetime.fromisoformat(body["at"])
        if given.tzinfo is None:
            raise ValueError("a dose needs its time")
        by = plain(body.get("by"), 40)
        entry = self.logs.log(
            link.child_id,
            "dose",
            {"medicine": plain(body["medicine"]), "dose": plain(body.get("dose"))},
            at=min(given, clock.now()),  # their clock may be a little ahead
            by_name=f"{by}, at {OTHER_HOME}" if by else OTHER_HOME,
        )
        for hook in self.on_their_dose:
            hook(link, entry)
        return ""

    # ----- medicines --------------------------------------------------------------------

    def _rows(self, link: Link) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM two_homes_medicines WHERE link_id = ? ORDER BY id", (link.id,)
        )

    def _row(self, link: Link, name: str) -> dict[str, Any] | None:
        found = (r for r in self._rows(link) if same_medicine(self._open(r["name"]), name))
        return next(found, None)

    def _put(self, link: Link, name: str, **values: Any) -> None:
        values["name"] = self._seal(name)
        row = self._row(link, name)
        if row is None:
            values["link_id"] = link.id
            marks = ", ".join("?" * len(values))
            self.db.execute(
                f"INSERT INTO two_homes_medicines ({', '.join(values)}) VALUES ({marks})",
                tuple(values.values()),
            )
            return
        sets = ", ".join(f"{column} = ?" for column in values)
        self.db.execute(
            f"UPDATE two_homes_medicines SET {sets} WHERE id = ?", (*values.values(), row["id"])
        )

    def _our_medicine(self, medicine: Medicine, stopped: bool) -> None:
        link = self.homes.linked(medicine.child_id)
        if link is None:
            return
        row, now, version = self._row(link, medicine.name), clock.now(), secrets.token_hex(8)
        said = {} if stopped else {"ours_said": 1, "ours_every": medicine.every_hours}
        self._put(
            link, medicine.name, medicine_id=None if stopped else medicine.id, version=version,
            made_at=to_utc_iso(now), stopped=int(stopped), earlier=None, **said,
        )  # fmt: skip
        body = {
            "name": medicine.name, "dose": medicine.dose, "instructions": medicine.instructions,
            "every": medicine.every_hours, "times": [f"{t:%H:%M}" for t in medicine.times],
            "starts": medicine.starts.isoformat(),
            "ends": medicine.ends.isoformat() if medicine.ends else None,
            "stopped": stopped, "version": version, "base": row["version"] if row else "",
        }  # fmt: skip
        self.note(link, "medicine", body, now)

    def _their_medicine(self, link: Link, body: dict[str, Any], at: str) -> str:
        name, version, stopped = plain(body["name"]), str(body["version"]), bool(body["stopped"])
        made_at = to_utc_iso(datetime.fromisoformat(at))
        if not name_key(name):
            raise ValueError("a medicine needs its name")
        theirs = Medicine(
            0, link.child_id, name, plain(body.get("dose")), plain(body.get("instructions"), 300),
            _hours(body.get("every")),
            tuple(sorted(time.fromisoformat(t) for t in body.get("times") or []))[:24],
            date.fromisoformat(body["starts"]),
            date.fromisoformat(body["ends"]) if body.get("ends") else None,
        )  # fmt: skip
        row = self._row(link, name)
        ours = self.medicines.saved_for(link.child_id, name)
        was = saved_words(ours) if ours else "stopped" if row else ""
        now = "stopped" if stopped else saved_words(theirs)
        after_ours = row is not None and body.get("base") == row["version"]
        newest = row is None or after_ours or (made_at, version) > (row["made_at"], row["version"])
        values: dict[str, Any] = {"version": version, "made_at": made_at, "stopped": int(stopped)}
        if not stopped:
            values |= {"theirs_said": 1, "theirs_every": theirs.every_hours}
        if newest:
            kept = None if stopped else self.medicines.keep(theirs)
            if stopped:
                self.medicines.end(link.child_id, name)
            values["medicine_id"] = kept.id if kept else None
        else:
            values = {k: v for k, v in values.items() if k.startswith("theirs")}
        if was and was != now:
            values |= {
                "earlier": self._seal(was if newest else now),
                "seen_here": 0,
                "seen_there": int(after_ours),  # they changed what we had: they've seen it
            }
        self._put(link, name, **values)
        if was == now:
            return ""
        said = f"{name} is stopped" if stopped else saved_words(theirs)
        if not newest:
            return f"{said}. Yours is newer, so it's the one shown, with theirs beside it"
        return f"{said}{' (it was ' + was + ')' if was and not stopped else ''}"

    def shared(self, link: Link) -> list[Shared]:
        """The medicines, for the page: those still given, and any change still to be seen."""
        found = []
        for row in self._rows(link):
            name = self._open(row["name"])
            medicine = self.medicines.saved_for(link.child_id, name)
            earlier = self._open(row["earlier"]) if row["earlier"] else ""
            if medicine is None and not (earlier and not row["seen_here"]):
                continue
            found.append(
                Shared(
                    row["id"], name, medicine, row["ours_every"], row["theirs_every"],
                    medicine is not None and self._differs(row), earlier, bool(row["seen_here"]),
                )
            )  # fmt: skip
        return found

    def _differs(self, row: dict[str, Any]) -> bool:
        said = row["ours_said"] and row["theirs_said"]
        return bool(said) and row["ours_every"] != row["theirs_every"]

    def intervals(self, child_id: int, name: str) -> tuple[float | None, float | None] | None:
        """(ours, theirs) while the homes differ about a medicine; None when they don't."""
        link = self.homes.linked(child_id)
        row = self._row(link, name) if link is not None else None
        return (row["ours_every"], row["theirs_every"]) if row and self._differs(row) else None

    def kept_alone(self, child_id: int, name: str) -> bool:
        """HH17: a medicine shared by a link that has ended, and given since then."""
        link = self.homes.of(child_id)
        medicine = self.medicines.saved_for(child_id, name)
        row = self._row(link, name) if link is not None and link.state == "ended" else None
        return row is not None and medicine is not None and row["medicine_id"] == medicine.id

    def _mine(self, actor: Member, link: Link, table: str, row_id: int) -> dict[str, Any]:
        """A row of the record a guardian here may answer for."""
        if not self.homes.children.can_act_for(actor.id, link.child_id):
            raise PermissionError("Only a child's guardian can do that.")
        row = self.db.one(f"SELECT * FROM {table} WHERE id = ? AND link_id = ?", (row_id, link.id))
        if row is None:
            raise HomesError("That isn't here any more.")
        return row

    def agree(self, actor: Member, link: Link, row_id: int, hours: float | None) -> bool:
        """A guardian here says which interval it is. True once both homes say the same."""
        row = self._mine(actor, link, "two_homes_medicines", row_id)
        if hours not in (row["ours_every"], row["theirs_every"]):
            raise HomesError("Pick one of the two.")
        name = self._open(row["name"])
        self._put(link, name, ours_said=1, ours_every=hours)
        self.note(link, "interval", {"name": name, "every": hours})
        return self._settled(link, name)

    def _settled(self, link: Link, name: str) -> bool:
        row = self._row(link, name)
        if row is None or self._differs(row):
            return False
        medicine = self.medicines.saved_for(link.child_id, name)
        if medicine is not None:
            self.medicines.set_interval(medicine.id, row["ours_every"])
        return True

    def _their_interval(self, link: Link, body: dict[str, Any], at: str) -> str:
        name = plain(body["name"])
        if self._row(link, name) is None:
            return ""
        hours = _hours(body.get("every"))
        self._put(link, name, theirs_said=1, theirs_every=hours)
        if self._settled(link, name):
            return f"Both homes agree on {name}: {every_words(hours)}"
        return f"They say {name} is {every_words(hours)}"

    def see(self, actor: Member, link: Link, row_id: int) -> None:
        """A guardian here has seen what a medicine was before."""
        row = self._mine(actor, link, "two_homes_medicines", row_id)
        name = self._open(row["name"])
        self._put(link, name, seen_here=1)
        self.note(link, "seen", {"name": name, "version": row["version"]})
        self._forget_earlier(link, name)

    def _their_seen(self, link: Link, body: dict[str, Any], at: str) -> str:
        name = plain(body["name"])
        row = self._row(link, name)
        if row is not None and row["version"] == body["version"]:
            self._put(link, name, seen_there=1)
            self._forget_earlier(link, name)
        return ""

    def _forget_earlier(self, link: Link, name: str) -> None:
        row = self._row(link, name)
        if row is not None and row["seen_here"] and row["seen_there"]:
            self._put(link, name, earlier=None)

    # ----- allergies --------------------------------------------------------------------

    def _allergy_rows(self, link: Link) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM two_homes_allergies WHERE link_id = ? AND NOT (gone_here AND "
            "gone_there) ORDER BY id",
            (link.id,),
        )

    def allergies(self, child_id: int) -> list[Allergy]:
        """What both homes know, linked or as kept when it ended (then a guardian here is
        enough to take one away)."""
        link = self.homes.of(child_id)
        if link is None or link.linked_at is None:
            return []
        return [
            Allergy(r["id"], self._open(r["words"]), bool(r["gone_here"]), bool(r["gone_there"]))
            for r in self._allergy_rows(link)
            if link.linked or not r["gone_here"]
        ]

    def allergy_words(self, child_id: int) -> list[str]:
        return [a.words for a in self.allergies(child_id)]

    def _allergy(self, link: Link, words: str) -> dict[str, Any] | None:
        same = (r for r in self._allergy_rows(link) if _same(self._open(r["words"]), words))
        return next(same, None)

    def _add(self, link: Link, words: str, *, setting: bool = False) -> None:
        words = plain(words, 120)
        if not name_key(words):
            raise HomesError("Which allergy?")
        row = self._allergy(link, words)
        if row is None:
            self.db.execute(
                "INSERT INTO two_homes_allergies (link_id, words, from_setting) VALUES (?, ?, ?)",
                (link.id, self._seal(words), int(setting)),
            )
        else:
            self.db.execute(
                "UPDATE two_homes_allergies SET gone_here = 0, gone_there = 0, "
                "from_setting = max(from_setting, ?) WHERE id = ?",
                (int(setting), row["id"]),
            )
        self.note(link, "allergy", {"words": words})

    def add_allergy(self, actor: Member, link: Link, words: str) -> None:
        if not self.homes.children.can_act_for(actor.id, link.child_id):
            raise PermissionError("Only a child's guardian can do that.")
        self._add(link, words)

    def take_away(self, actor: Member, link: Link, row_id: int) -> bool:
        """A guardian here takes an allergy away. True once it's gone: when a guardian in the
        other home has too."""
        row = self._mine(actor, link, "two_homes_allergies", row_id)
        return self._take_away(link, row)

    def _take_away(self, link: Link, row: dict[str, Any]) -> bool:
        self.db.execute("UPDATE two_homes_allergies SET gone_here = 1 WHERE id = ?", (row["id"],))
        if link.linked:
            self.note(link, "allergy_gone", {"words": self._open(row["words"])})
        return bool(row["gone_there"]) or not link.linked

    def keep_allergy(self, actor: Member, link: Link, row_id: int) -> None:
        """It stays, whichever home asked to take it away."""
        row = self._mine(actor, link, "two_homes_allergies", row_id)
        self._kept(row["id"])
        self.note(link, "allergy_kept", {"words": self._open(row["words"])})

    def _kept(self, row_id: int) -> None:
        self.db.execute(
            "UPDATE two_homes_allergies SET gone_here = 0, gone_there = 0 WHERE id = ?", (row_id,)
        )

    def _their_allergy(self, link: Link, body: dict[str, Any], at: str) -> str:
        words = plain(body["words"], 120)
        row = self._allergy(link, words)
        if row is not None:
            self._kept(row["id"])
            return ""
        self.db.execute(
            "INSERT INTO two_homes_allergies (link_id, words) VALUES (?, ?)",
            (link.id, self._seal(words)),
        )
        return f"An allergy: {words}"

    def _their_allergy_gone(self, link: Link, body: dict[str, Any], at: str) -> str:
        row = self._allergy(link, plain(body["words"], 120))
        if row is None:
            return ""
        self.db.execute("UPDATE two_homes_allergies SET gone_there = 1 WHERE id = ?", (row["id"],))
        words = self._open(row["words"])
        if row["gone_here"]:
            return f"Both homes have taken away the allergy to {words}"
        return f"They say there's no allergy to {words} now. It stays until you say so too"

    def _their_allergy_kept(self, link: Link, body: dict[str, Any], at: str) -> str:
        row = self._allergy(link, plain(body["words"], 120))
        if row is not None:
            self._kept(row["id"])
        return ""

    def from_settings(self, link: Link) -> None:
        """The Allergies setting here, kept in step. It's for every child of this home, so it
        crosses only while there's one: with two, a guardian adds each on the child's page."""
        said = self.setting(self.homes.children.get(link.child_id))
        if said is None:
            return
        rows = self._allergy_rows(link)
        for words in said:
            if not any(_same(self._open(r["words"]), words) and r["from_setting"] for r in rows):
                self._add(link, words, setting=True)
        for row in rows:
            known = any(_same(self._open(row["words"]), w) for w in said)
            if row["from_setting"] and not row["gone_here"] and not known:
                self._take_away(link, row)

    def known_allergies(self, child: Child) -> list[str]:
        """All that's known here, for who gives the child a dose (HH22): the setting's words
        as they are, though it's for every child of this home, and both homes' list."""
        on = self.homes.children.stage(child.id)
        model = ALLERGIES.get(on.stage.id) if on is not None else None
        said = getattr(self.homes.store.household(model), "allergies", "") if model else ""
        found = [said] if said else []
        found += [w for w in self.allergy_words(child.id) if name_key(w) not in name_key(said)]
        return found

    def setting(self, child: Child) -> list[str] | None:
        """What the setting says, one each; None when it can't be about this child alone."""
        on = self.homes.children.stage(child.id)
        model = ALLERGIES.get(on.stage.id) if on is not None else None
        if model is None or len(self.homes.children.children()) != 1:
            return None
        words: str = getattr(self.homes.store.household(model), "allergies", "")
        parts = [plain(p, 120) for p in re.split(r"[,;\n]|\.\s", words)]
        return [p for p in parts if name_key(p) and not NONE_KNOWN.match(p)]


def _same(a: str, b: str) -> bool:
    return name_key(a) == name_key(b)


__all__ = ["Allergy", "Record", "Shared", "every_words"]
