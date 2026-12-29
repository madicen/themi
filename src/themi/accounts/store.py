"""Reading and changing the family, members, invites and linked accounts.

Every change takes an `actor`: the member making it, or `SYSTEM` for the
server operator at the command line. Permission rules live here so the bot,
website and CLI all enforce the same ones:

- Only admins (or SYSTEM) manage members, roles, devices and family settings.
- Members change their own personal settings and linked accounts.
- The family always keeps at least one admin.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError

from themi import clock
from themi.accounts.device_names import household_names, without_serial
from themi.accounts.household import HouseholdSettings
from themi.accounts.models import (
    TRACKING_INPUTS,
    BusyTime,
    Child,
    ChildChange,
    Device,
    DeviceSource,
    Direction,
    Family,
    LinkedAccount,
    LoggedMessage,
    Member,
    MemberKind,
    Reading,
    Role,
    TrackingInput,
    Workspace,
)
from themi.accounts.preferences import Preferences
from themi.accounts.spoken import DEFAULT, PRONOUNS
from themi.accounts.ties import Ties
from themi.storage.db import Database
from themi.storage.secrets import Cipher, Secret


class SystemActor:
    """The server operator, acting through the CLI on the machine itself."""

    def __repr__(self) -> str:
        return "SYSTEM"


SYSTEM = SystemActor()
Actor = Member | SystemActor

INVITE_TTL = timedelta(hours=24)
TAKE_BACK = timedelta(days=1)  # HH5: a guardian added by mistake
# F34g: pictures sent in chat Themi looks at a day. Michael, 2026-11-07: 100 (the column's
# own default, from migration 0136, is still 30).
PICTURE_DAILY_CAP = 100
INVITE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L
# IN2: the services accounts are at, and the makers of devices, are whatever modules know: a
# short name in lower case ("google", "lg_thinq").
SERVICE_NAME = re.compile(r"[a-z][a-z0-9_]{1,39}")
SIGN_INS = ("oauth", "password", "link")
APPLIANCES = ("washer", "dryer", "dishwasher", "vacuum", "feeder", "litter_box", "fridge")
TASK_KINDS = ("text", "call", "physical", "errand")
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MENU_BAR_MAX = 4  # pages on the website's menu bar, before More (F28c)


class AccountsError(Exception):
    pass


class PermissionDenied(AccountsError):
    pass


class NotFound(AccountsError):
    pass


class InviteError(AccountsError):
    """Deliberately vague: an unknown, used and expired code all look the same."""


class InvalidValue(AccountsError, ValueError):
    pass


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def parse_hhmm(value: str | time) -> time:
    if isinstance(value, time):
        return value.replace(second=0, microsecond=0)
    try:
        hours, minutes = value.split(":")
        return time(int(hours), int(minutes))
    except (ValueError, AttributeError) as exc:
        raise InvalidValue(f"expected a time like 21:30, got {value!r}") from exc


MAX_BUSY_TIMES = 10
PHRASING_STYLES = ("plain", "gentle")
MAX_PHRASING_NOTES = 500
MAX_CHART_LIMIT = 10
MAX_FOCUS_COUNT = 10  # things "for now" when it's too much (O1a)
MAX_DAY_BUDGET = 20  # things on a day, when the rest is spread out (O1b)
NOISE_EMAILS = ("daily", "twice", "every_other_day")  # F16b


def _check_pronouns(pronouns: str) -> None:
    if pronouns not in PRONOUNS:
        raise InvalidValue("pronouns are she, he or they")


def _busy_json(busy: BusyTime) -> dict[str, Any]:
    if not busy.days:
        raise InvalidValue("a busy time needs at least one day")
    if any(day not in range(7) for day in busy.days):
        raise InvalidValue("busy days must be days of the week (0 is Monday)")
    if busy.end <= busy.start:
        raise InvalidValue("a busy time has to end after it starts, on the same day")
    return {
        "days": sorted(set(busy.days)),
        "start": busy.start.strftime("%H:%M"),
        "end": busy.end.strftime("%H:%M"),
    }


def _hash_code(code: str) -> str:
    normalised = "".join(ch for ch in code.upper() if ch.isalnum())
    return hashlib.sha256(normalised.encode()).hexdigest()


# CR20a2: a member with their Telegram id, which is kept in member_identities.
MEMBERS = (
    "SELECT m.*, (SELECT i.external_id FROM member_identities i WHERE i.member_id = m.id "
    "AND i.channel = 'telegram') AS telegram_id, (SELECT group_concat(i.channel) FROM "
    "member_identities i WHERE i.member_id = m.id) AS channel_names FROM members m"
)
TELEGRAM = "telegram"
# KM1: the everyday member list is the people who use Themi. A child is a member the
# guardians run; she joins a list only where a caller asks for children.
NOT_CHILD = "m.kind != 'child'"
# MG8: a member whose account has moved away is held during the hand-over: the household's
# lists leave her out (she still signs in and reads her own copy, by her id).
NOT_HELD = "m.held_until IS NULL"


def _member_from_row(row: dict[str, Any]) -> Member:
    return Member(
        id=row["id"],
        name=row["name"],
        role=Role(row["role"]),
        telegram_user_id=int(row["telegram_id"]) if row["telegram_id"] is not None else None,
        channels=tuple(sorted(row["channel_names"].split(","))) if row["channel_names"] else (),
        quiet_start=parse_hhmm(row["quiet_start"]),
        quiet_end=parse_hhmm(row["quiet_end"]),
        daily_limit=row["daily_limit"],
        pda_enabled=bool(row["pda_enabled"]),
        pda_strength=row["pda_strength"],
        recovery_hours=row["recovery_hours"],
        tracking={  # the core five, and any a module declared (EM3) that was set
            **dict.fromkeys(TRACKING_INPUTS, True),
            **{k: bool(v) for k, v in json.loads(row["tracking"]).items()},
        },
        created_at=_parse_dt(row["created_at"]),
        kind_costs={k: float(v) for k, v in json.loads(row["kind_costs"]).items()},
        email=row["email"],
        busy_times=tuple(
            BusyTime(tuple(b["days"]), parse_hhmm(b["start"]), parse_hhmm(b["end"]))
            for b in json.loads(row["busy_times"])
        ),
        phrasing=row["phrasing"],
        phrasing_notes=row["phrasing_notes"],
        listen_first=bool(row["listen_first"]),
        menu_bar=tuple(json.loads(row["menu_bar"])) if row["menu_bar"] else None,
        day_ends=row["day_ends"],
        first_surface=row["first_surface"],
        kind=MemberKind(row["kind"]),
        nickname=row["nickname"],
        pronouns=row["pronouns"],
    )


def _account_from_row(row: dict[str, Any], uses: Mapping[str, bool]) -> LinkedAccount:
    return LinkedAccount(
        id=row["id"],
        member_id=row["member_id"],
        provider=row["provider"],
        address=row["address"],
        labels=tuple(json.loads(row["labels"])),
        enabled=bool(row["enabled"]),
        created_at=_parse_dt(row["created_at"]),
        urgent_senders=tuple(json.loads(row["urgent_senders"])),
        scopes=tuple(json.loads(row["scopes"])),
        kind=row["kind"],
        uses=uses,
        retired_at=_parse_dt(row["retired_at"]) if row["retired_at"] else None,
        lost_at=_parse_dt(row["lost_at"]) if row["lost_at"] else None,
        servers=json.loads(row["servers"]),
    )


# What a device and each way of reading it both keep
SOURCE_COLUMNS = "provider, external_id, name, appliance, credentials, created_at"


def _source_from_row(row: dict[str, Any]) -> DeviceSource:
    return DeviceSource(
        id=row["id"],
        device_id=row["device_id"],
        provider=row["provider"],
        external_id=row["external_id"],
        name=row["name"],
        appliance=row["appliance"],
    )


def _device_from_row(row: dict[str, Any], name: str) -> Device:
    return Device(
        id=row["id"],
        provider=row["provider"],
        external_id=row["external_id"],
        name=name,
        appliance=row["appliance"],
        created_at=_parse_dt(row["created_at"]),
        maker_name=row["name"],
    )


CURRENCY_FIXED_TEXT = (
    "The currency can't change once there are amounts in it: what's kept would mean something else"
)


class AccountStore:
    def __init__(self, db: Database, cipher: Cipher) -> None:
        self.db = db
        self._cipher = cipher
        self.home_words = "family"  # TP6: what the template says its home is (at_home)
        self.ties = Ties(self)  # HH3: partners, and who may be told
        self.inputs: dict[str, TrackingInput] = {}  # EM3: switches modules declared
        # HH12: whether a module has amounts kept: then the currency they're in can't change
        self.money_kept: list[Callable[[], bool]] = []
        # IN14: told before a linked account is deleted, with everything read from it
        self.before_removing: list[Callable[[LinkedAccount], None]] = []

    def declare_input(self, declared: TrackingInput) -> None:
        """EM3: a module's own tracking switch, on by default like the core five."""
        if declared.name in TRACKING_INPUTS:
            raise ValueError(f"{declared.name} is a core tracking input")
        self.inputs.setdefault(declared.name, declared)

    def tracking_inputs(self) -> tuple[str, ...]:
        """Every switch on this Themi: the core five, then the declared ones."""
        return (*TRACKING_INPUTS, *self.inputs)

    @property
    def cipher(self) -> Cipher:
        return self._cipher

    # ----- household settings (CR7c) ---------------------------------------------

    def household[H: HouseholdSettings](self, model: type[H]) -> H:
        """The household's settings for one module: what an admin set, else the defaults."""
        rows = self.db.query(
            "SELECT key, value FROM household_settings WHERE module = ?", (model.module,)
        )
        stored = {r["key"]: json.loads(r["value"]) for r in rows if r["key"] in model.model_fields}
        return model(**stored)

    def save_household[H: HouseholdSettings](
        self, actor: Actor, model: type[H], **changes: Any
    ) -> H:
        """Change some of the household's settings for a module: admins only. None leaves a
        value as it is."""
        self._require_admin(actor)
        changes = {k: v for k, v in changes.items() if v is not None}
        current = self.household(model)
        try:
            updated = model(**{**current.model_dump(), **changes})
        except ValidationError as exc:
            message = str(exc.errors()[0].get("msg", "")).removeprefix("Value error, ")
            raise InvalidValue(message) from exc
        dumped = updated.model_dump(mode="json")
        if (
            model.module == "region"
            and dumped["currency"] != current.model_dump()["currency"]
            and any(kept() for kept in self.money_kept)
        ):
            raise InvalidValue(CURRENCY_FIXED_TEXT)
        with self.db.transaction():
            for key in changes:
                self.set_household_value(model.module, key, dumped[key])
        return updated

    def set_household_value(self, module: str, key: str, value: Any) -> None:
        """One household setting, as it is (no checks): for first-run setup, which asks
        for a module's setting before any module is loaded."""
        self.db.execute(
            "INSERT INTO household_settings (module, key, value, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (module, key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            (module, key, json.dumps(value), clock.now().isoformat()),
        )
        if module == "region":  # HH12: how times and amounts are written, from now on
            from themi.accounts.region import refresh

            refresh(self)

    # ----- module preferences (CR7a) ---------------------------------------------

    def preferences[P: Preferences](self, member_id: int, model: type[P]) -> P:
        """This member's preferences for one module: what they set, else the defaults."""
        rows = self.db.query(
            "SELECT key, value FROM member_preferences WHERE member_id = ? AND module = ?",
            (member_id, model.module),
        )
        stored = {r["key"]: json.loads(r["value"]) for r in rows if r["key"] in model.model_fields}
        return model(**stored)

    def save_preferences[P: Preferences](
        self, actor: Actor, member_id: int, model: type[P], **changes: Any
    ) -> P:
        """Change some of this member's preferences for a module: only the member themselves
        (or SYSTEM), as with their other settings. A None value is left as it is."""
        self._require_self(actor, member_id)
        self.get_member(member_id)
        changes = {k: v for k, v in changes.items() if v is not None}
        current = self.preferences(member_id, model)
        try:
            updated = model(**{**current.model_dump(), **changes})
        except ValidationError as exc:
            message = str(exc.errors()[0].get("msg", "")).removeprefix("Value error, ")
            raise InvalidValue(message) from exc
        now = clock.now().isoformat()
        dumped = updated.model_dump(mode="json")  # a time as "07:15:00"
        with self.db.transaction():
            for key in changes:
                self.db.execute(
                    "INSERT INTO member_preferences (member_id, module, key, value, updated_at) "
                    "VALUES (?, ?, ?, ?, ?) ON CONFLICT (member_id, module, key) "
                    "DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                    (member_id, model.module, key, json.dumps(dumped[key]), now),
                )
        return updated

    # ----- permission helpers -------------------------------------------------

    def _require_admin(self, actor: Actor) -> None:
        if isinstance(actor, SystemActor):
            return
        # Re-read the role: a Member object held elsewhere may predate a demotion.
        row = self.db.one("SELECT role FROM members WHERE id = ?", (actor.id,))
        if row is None or row["role"] != Role.ADMIN.value:
            raise PermissionDenied("only an admin can do that")

    @staticmethod
    def _require_self(actor: Actor, member_id: int) -> None:
        if isinstance(actor, SystemActor):
            return
        if actor.id != member_id:
            raise PermissionDenied("members can only change their own settings")

    # ----- family -------------------------------------------------------------

    def get_workspace(self) -> Workspace | None:
        """CR9: the workspace this database is (one per database; row 1)."""
        row = self.db.one("SELECT * FROM family WHERE id = 1")
        if row is None:
            return None
        return Workspace(
            name=row["name"],
            timezone=row["timezone"],
            created_at=_parse_dt(row["created_at"]),
            task_owners={k: int(v) for k, v in json.loads(row["task_owners"]).items()},
            handover_cost=float(row["handover_cost"]),
            template=row.get("template", "family"),  # a schema from before CR9: the family
        )

    def get_family(self) -> Family | None:
        """The family template's name for `get_workspace` (CR9): its callers stay."""
        return self.get_workspace()

    def create_family(self, name: str, timezone: str, template: str = "family") -> Family:
        if self.get_family() is not None:
            raise AccountsError("this server already has a family")
        name = name.strip()
        if not name:
            raise InvalidValue("the family needs a name")
        _validate_timezone(timezone)
        now = _iso(clock.now())
        self.db.execute(
            "INSERT INTO family (id, name, timezone, template, created_at, updated_at) "
            "VALUES (1, ?, ?, ?, ?, ?)",
            (name, timezone, template, now, now),
        )
        family = self.get_family()
        assert family is not None
        return family

    def update_family(
        self,
        actor: Actor,
        *,
        name: str | None = None,
        timezone: str | None = None,
        task_owners: dict[str, int | None] | None = None,
        handover_cost: float | None = None,
    ) -> Family:
        self._require_admin(actor)
        if self.get_family() is None:
            raise NotFound("no family has been set up yet")
        changes: dict[str, Any] = {}
        if name is not None:
            if not name.strip():
                raise InvalidValue("the family needs a name")
            changes["name"] = name.strip()
        if timezone is not None:
            _validate_timezone(timezone)
            changes["timezone"] = timezone
        if task_owners is not None:
            owners = {}
            for kind, member_id in task_owners.items():
                if kind not in TASK_KINDS:
                    raise InvalidValue(f"unknown task kind {kind!r}")
                if member_id is not None:
                    self.get_member(member_id)
                    owners[kind] = member_id
            changes["task_owners"] = json.dumps(owners)
        if handover_cost is not None:
            if not 0 <= handover_cost <= 50:
                raise InvalidValue("the hand-over cost must be between 0 and 50")
            changes["handover_cost"] = float(handover_cost)
        if changes:
            changes["updated_at"] = _iso(clock.now())
            assignments = ", ".join(f"{column} = :{column}" for column in changes)
            self.db.execute(f"UPDATE family SET {assignments} WHERE id = 1", changes)
        family = self.get_family()
        assert family is not None
        return family

    # ----- members ------------------------------------------------------------

    def list_members(self) -> list[Member]:
        """The people who use Themi: adults (and, from the Teen stage, young adults). Never a
        child (KM1): everything that works over "the members" keeps its meaning."""
        return [
            _member_from_row(r)
            for r in self.db.query(f"{MEMBERS} WHERE {NOT_CHILD} AND {NOT_HELD} ORDER BY m.id")
        ]

    def everyone(self) -> list[Member]:
        """KM1: every household member, children too, each with their `kind`."""
        return [
            _member_from_row(r) for r in self.db.query(f"{MEMBERS} WHERE {NOT_HELD} ORDER BY m.id")
        ]

    def set_image_cap(self, member_id: int, cap: int) -> None:
        """BD4a: how many pictures Themi draws for them a day."""
        self.db.execute("UPDATE members SET image_daily_cap = ? WHERE id = ?", (cap, member_id))

    def set_picture_cap(self, member_id: int, cap: int) -> None:
        """F34gb: how many of the pictures they send Themi looks at a day."""
        self.db.execute("UPDATE members SET picture_daily_cap = ? WHERE id = ?", (cap, member_id))

    def set_calendar_labels(self, member_id: int, labels: dict[str, str]) -> None:
        """What their work shows as on the family's calendar, where it isn't the usual."""
        self.db.execute(
            "UPDATE members SET calendar_labels = ? WHERE id = ?",
            (json.dumps(labels) if labels else None, member_id),
        )

    def set_family_calendar(self, account_id: int | None, name: str) -> None:
        """Whose Google account the family's calendar is in, and what it's called."""
        self.db.execute(
            "UPDATE family SET calendar_account_id = ?, calendar_name = ? WHERE id = 1",
            (account_id, name),
        )

    def hold_member(self, member_id: int, until: datetime | None) -> None:
        """MG8: hold her old copy until `until` (a move's hand-over), or lift the hold."""
        self.db.execute(
            "UPDATE members SET held_until = ? WHERE id = ?",
            (_iso(until) if until is not None else None, member_id),
        )

    def get_member(self, member_id: int) -> Member:
        row = self.db.one(f"{MEMBERS} WHERE m.id = ?", (member_id,))
        if row is None:
            raise NotFound(f"no member with id {member_id}")
        return _member_from_row(row)

    def member_by_name(self, name: str) -> Member | None:
        """A person by name; never a child (KM1: `child_by_name` finds her)."""
        row = self.db.one(
            f"{MEMBERS} WHERE m.name = ? AND {NOT_CHILD} AND {NOT_HELD}", (name.strip(),)
        )
        return _member_from_row(row) if row else None

    # ----- children (KM1) ------------------------------------------------------------

    def _child_from_row(self, row: dict[str, Any]) -> Child:
        return Child(
            id=row["id"],
            name=row["name"],
            nickname=row["nickname"],
            birth_date=date.fromisoformat(self._cipher.decrypt(row["birth_date"]).reveal()),
            created_at=_parse_dt(row["created_at"]),
            pronouns=row["pronouns"],
        )

    def list_children(self) -> list[Child]:
        rows = self.db.query(
            "SELECT * FROM members WHERE kind = 'child' AND held_until IS NULL ORDER BY id"
        )
        return [self._child_from_row(r) for r in rows]

    def get_child(self, child_id: int) -> Child:
        row = self.db.one("SELECT * FROM members WHERE id = ? AND kind = 'child'", (child_id,))
        if row is None:
            raise NotFound(f"no child with id {child_id}")
        return self._child_from_row(row)

    def child_by_name(self, name: str) -> Child | None:
        """By her name or what the family calls her, either case ("allie" finds Alex)."""
        wanted = name.strip().lower()
        return next(
            (c for c in self.list_children() if wanted in (c.name.lower(), c.nickname.lower())),
            None,
        )

    def create_child(
        self,
        actor: Actor,
        name: str,
        birth_date: date,
        nickname: str = "",
        pronouns: str = DEFAULT,
        guardians: Collection[int] | None = None,
    ) -> Child:
        """An admin adds a child: a member with no login, channels, email, AI keys or tracking
        inputs, whose birth date is kept encrypted. `guardians` are the adults who act for the
        child, as the admin says (HH5): never everyone who lives here. Left out, it's the
        admin alone, or the only adult there is."""
        if self.get_family() is None:
            raise AccountsError("set up the family before adding a child")
        if not self.list_members():
            raise AccountsError("add a parent before adding a child")
        self._require_admin(actor)
        name, nickname = name.strip(), nickname.strip()
        if not name:
            raise InvalidValue("a child needs a name")
        _check_pronouns(pronouns)
        if birth_date > clock.now().date():
            raise InvalidValue("the birth date can't be in the future")
        taken = {m.name.lower() for m in self.everyone()} | {
            c.nickname.lower() for c in self.list_children() if c.nickname
        }
        if name.lower() in taken or (nickname and nickname.lower() in taken):
            raise InvalidValue(f"there's already someone called {nickname or name}")
        chosen = self._first_guardians(actor, guardians)
        now = _iso(clock.now())
        given_by = None if isinstance(actor, SystemActor) else actor.id
        with self.db.transaction():
            child_id = self.db.execute(
                "INSERT INTO members (name, role, kind, nickname, pronouns, birth_date, "
                "tracking, picture_daily_cap, created_at, updated_at) "
                "VALUES (?, 'member', 'child', ?, ?, ?, ?, 0, ?, ?)",
                (
                    name,
                    nickname,
                    pronouns,
                    self._cipher.encrypt(birth_date.isoformat()),
                    json.dumps(dict.fromkeys(TRACKING_INPUTS, False)),
                    now,
                    now,
                ),
            )
            for adult_id in chosen:
                self.db.execute(
                    "INSERT INTO member_guardians (child_id, adult_id, since, given_by) "
                    "VALUES (?, ?, ?, ?)",
                    (child_id, adult_id, now, given_by),
                )
        return self.get_child(child_id)

    def _first_guardians(self, actor: Actor, chosen: Collection[int] | None) -> list[int]:
        adults = [m.id for m in self.list_members() if not m.is_child]
        if chosen is None:
            chosen = adults if isinstance(actor, SystemActor) else [actor.id]
            if len(chosen) > 1:
                raise InvalidValue("say who the child's guardians are")
        if not chosen:
            raise InvalidValue("a child always has at least one guardian")
        if not set(chosen) <= set(adults):
            raise InvalidValue("a guardian is a grown-up who's here")
        return sorted(set(chosen))

    def set_child_pronouns(self, actor: Member, child_id: int, pronouns: str) -> Child:
        """F87: a guardian says which pronouns the child goes by."""
        if not self.can_act_for(actor.id, child_id):
            raise PermissionDenied("only a child's guardians can change that")
        _check_pronouns(pronouns)
        self.db.execute(
            "UPDATE members SET pronouns = ?, updated_at = ? WHERE id = ?",
            (pronouns, _iso(clock.now()), child_id),
        )
        return self.get_child(child_id)

    def rename_child(self, actor: Member, child_id: int, name: str, nickname: str) -> Child:
        """WS11: a guardian changes her name, or what the family calls her."""
        if not self.can_act_for(actor.id, child_id):
            raise PermissionDenied("only a child's guardians can change that")
        name, nickname = name.strip(), nickname.strip()
        if not name:
            raise InvalidValue("a child needs a name")
        taken = {m.name.lower() for m in self.everyone() if m.id != child_id} | {
            c.nickname.lower() for c in self.list_children() if c.nickname and c.id != child_id
        }
        if name.lower() in taken or (nickname and nickname.lower() in taken):
            raise InvalidValue(f"there's already someone called {nickname or name}")
        self.db.execute(
            "UPDATE members SET name = ?, nickname = ?, updated_at = ? WHERE id = ?",
            (name, nickname, _iso(clock.now()), child_id),
        )
        return self.get_child(child_id)

    # ----- guardians (KM2) -----------------------------------------------------------

    def guardians(self, child_id: int) -> list[Member]:
        rows = self.db.query(
            f"{MEMBERS} JOIN member_guardians g ON g.adult_id = m.id WHERE g.child_id = ? "
            "ORDER BY m.id",
            (child_id,),
        )
        return [_member_from_row(r) for r in rows]

    def children_of(self, adult_id: int) -> list[Child]:
        rows = self.db.query(
            "SELECT m.* FROM members m JOIN member_guardians g ON g.child_id = m.id "
            "WHERE g.adult_id = ? AND m.kind = 'child' AND m.held_until IS NULL ORDER BY m.id",
            (adult_id,),
        )
        return [self._child_from_row(r) for r in rows]

    def can_act_for(self, adult_id: int, child_id: int) -> bool:
        return bool(
            self.db.one(
                "SELECT 1 FROM member_guardians WHERE child_id = ? AND adult_id = ?",
                (child_id, adult_id),
            )
        )

    def add_guardian(self, actor: Actor, child_id: int, adult_id: int) -> None:
        """An admin makes another adult a guardian (a grandparent who lives with them)."""
        self._require_admin(actor)
        self.get_child(child_id)
        adult = self.get_member(adult_id)
        if adult.is_child:
            raise InvalidValue("a guardian is a grown-up")
        self.db.execute(
            "INSERT OR IGNORE INTO member_guardians (child_id, adult_id, since, given_by) "
            "VALUES (?, ?, ?, ?)",
            (
                child_id,
                adult_id,
                _iso(clock.now()),
                None if isinstance(actor, SystemActor) else actor.id,
            ),
        )

    def child_changes(self, child_id: int | None = None) -> list[ChildChange]:
        rows = self.db.query(
            "SELECT * FROM child_changes"
            + (" WHERE child_id = ?" if child_id is not None else "")
            + " ORDER BY id",
            (child_id,) if child_id is not None else (),
        )
        return [self._change_from_row(r) for r in rows]

    def _change_from_row(self, row: dict[str, Any]) -> ChildChange:
        yes = self.db.query(
            "SELECT adult_id FROM child_change_yes WHERE change_id = ? ORDER BY said_at, adult_id",
            (row["id"],),
        )
        return ChildChange(
            id=row["id"],
            child_id=row["child_id"],
            change=row["change"],
            adult_id=row["adult_id"],
            asked_by=row["asked_by"],
            asked_at=_parse_dt(row["asked_at"]),
            said_yes=tuple(r["adult_id"] for r in yes),
        )

    def ask_child_change(
        self, actor: Member, child_id: int, change: str, adult_id: int | None = None
    ) -> ChildChange | None:
        """A guardian asks to remove the child, or a guardian (KM2). It happens once every
        guardian has said yes; the asker's ask is their yes. One someone else added in the last
        day is taken back without that one's own yes (HH5: a wrong tick). Returns the change
        still waiting, or None when it's done."""
        if not self.can_act_for(actor.id, child_id):
            raise PermissionDenied("only a child's guardians can change that")
        if change not in ("remove_child", "remove_guardian"):
            raise InvalidValue(f"unknown change {change!r}")
        if change == "remove_guardian":
            if adult_id is None or not self.can_act_for(adult_id, child_id):
                raise InvalidValue("that person isn't the child's guardian")
            if len(self.guardians(child_id)) == 1:
                raise InvalidValue("a child always has at least one guardian")
        else:
            adult_id = None
        same = next(
            (
                c
                for c in self.child_changes(child_id)
                if c.change == change and c.adult_id == adult_id
            ),
            None,
        )
        now = _iso(clock.now())
        if same is None:
            change_id = self.db.execute(
                "INSERT INTO child_changes (child_id, change, adult_id, asked_by, asked_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (child_id, change, adult_id, actor.id, now),
            )
        else:
            change_id = same.id
        self.db.execute(
            "INSERT OR IGNORE INTO child_change_yes (change_id, adult_id, said_at) "
            "VALUES (?, ?, ?)",
            (change_id, actor.id, now),
        )
        return self._settle_change(change_id)

    def say_yes(self, actor: Member, change_id: int) -> ChildChange | None:
        """Another guardian agrees. None once the change has happened."""
        row = self.db.one("SELECT * FROM child_changes WHERE id = ?", (change_id,))
        if row is None:
            raise NotFound("that change isn't waiting any more")
        return self.ask_child_change(actor, row["child_id"], row["change"], row["adult_id"])

    def cancel_child_change(self, actor: Member, change_id: int) -> None:
        row = self.db.one("SELECT child_id FROM child_changes WHERE id = ?", (change_id,))
        if row is None:
            return
        if not self.can_act_for(actor.id, row["child_id"]):
            raise PermissionDenied("only a child's guardians can change that")
        self.db.execute("DELETE FROM child_changes WHERE id = ?", (change_id,))

    def _just_added(self, change: ChildChange) -> bool:
        """Whether someone else made them a guardian within `TAKE_BACK`, and asks in it."""
        row = self.db.one(
            "SELECT since, given_by FROM member_guardians WHERE child_id = ? AND adult_id = ?",
            (change.child_id, change.adult_id),
        )
        return (
            row is not None
            and row["given_by"] is not None
            and row["given_by"] != change.adult_id
            and change.asked_at <= _parse_dt(row["since"]) + TAKE_BACK
        )

    def _settle_change(self, change_id: int) -> ChildChange | None:
        row = self.db.one("SELECT * FROM child_changes WHERE id = ?", (change_id,))
        assert row is not None
        change = self._change_from_row(row)
        needed = {g.id for g in self.guardians(change.child_id)}
        if change.change == "remove_guardian" and self._just_added(change):
            needed.discard(change.adult_id or 0)
        if not needed <= set(change.said_yes):
            return change
        with self.db.transaction():
            if change.change == "remove_child":
                self.db.execute("DELETE FROM members WHERE id = ?", (change.child_id,))
            else:
                self.db.execute(
                    "DELETE FROM member_guardians WHERE child_id = ? AND adult_id = ?",
                    (change.child_id, change.adult_id),
                )
                self.db.execute("DELETE FROM child_changes WHERE id = ?", (change_id,))
        return None

    def _refuse_child(self, member_id: int, what: str) -> None:
        """A child has none of these until a stage grants it (KM1; KT, KN)."""
        kind = self.db.scalar("SELECT kind FROM members WHERE id = ?", (member_id,))
        if kind == MemberKind.CHILD:
            raise InvalidValue(f"a child doesn't have {what} yet")

    def member_by_telegram(self, telegram_user_id: int) -> Member | None:
        return self.member_by_identity(TELEGRAM, str(telegram_user_id))

    # ----- channel identities (CR20a2) ---------------------------------------------------

    def member_by_identity(self, channel: str, external_id: str) -> Member | None:
        """Who this is on that channel ("telegram", their user id), if anyone."""
        row = self.db.one(
            "SELECT member_id FROM member_identities WHERE channel = ? AND external_id = ?",
            (channel, external_id),
        )
        return self.get_member(row["member_id"]) if row is not None else None

    def identity(self, member_id: int, channel: str) -> str | None:
        """The member's id on that channel, if they're on it."""
        return self.db.scalar(
            "SELECT external_id FROM member_identities WHERE member_id = ? AND channel = ?",
            (member_id, channel),
        )

    def identities(self, member_id: int) -> dict[str, str]:
        rows = self.db.query(
            "SELECT channel, external_id FROM member_identities WHERE member_id = ?",
            (member_id,),
        )
        return {r["channel"]: r["external_id"] for r in rows}

    def set_identity(self, member_id: int, channel: str, external_id: str) -> None:
        """Pairs the member with an account on a channel (their old one there goes)."""
        self._refuse_child(member_id, "a chat account")
        self.db.execute(
            "INSERT INTO member_identities (member_id, channel, external_id, created_at) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (member_id, channel) DO UPDATE SET "
            "external_id = excluded.external_id, created_at = excluded.created_at",
            (member_id, channel, external_id, _iso(clock.now())),
        )

    def member_by_email(self, email: str) -> Member | None:
        row = self.db.one(f"{MEMBERS} WHERE lower(m.email) = ?", (email.strip().lower(),))
        return _member_from_row(row) if row else None

    def set_email(self, actor: Actor, member_id: int, email: str | None) -> Member:
        """The Google address a member signs in with. Admins set it (and SYSTEM, at setup)."""
        self._require_admin(actor)
        self.get_member(member_id)
        address = (email or "").strip().lower() or None
        if address is not None:
            self._refuse_child(member_id, "a sign-in address")
        if address is not None:
            if not EMAIL_PATTERN.fullmatch(address):
                raise InvalidValue(f"{address!r} doesn't look like an email address")
            other = self.member_by_email(address)
            if other is not None and other.id != member_id:
                raise InvalidValue(f"{address} already belongs to {other.name}")
        self.db.execute(
            "UPDATE members SET email = ?, updated_at = ? WHERE id = ?",
            (address, _iso(clock.now()), member_id),
        )
        return self.get_member(member_id)

    def create_member(self, actor: Actor, name: str, role: Role = Role.MEMBER) -> Member:
        if self.get_family() is None:
            raise AccountsError("set up the family before adding members")
        has_members = self.db.scalar("SELECT COUNT(*) FROM members") > 0
        if not has_members and not isinstance(actor, SystemActor):
            raise PermissionDenied("the first member is created from the server")
        if not has_members and role is not Role.ADMIN:
            raise InvalidValue("the first member must be an admin")
        self._require_admin(actor)
        name = name.strip()
        if not name:
            raise InvalidValue("a member needs a name")
        if self.member_by_name(name) is not None:
            raise InvalidValue(f"there's already a member called {name}")
        now = _iso(clock.now())
        member_id = self.db.execute(
            "INSERT INTO members (name, role, tracking, picture_daily_cap, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                name,
                role.value,
                json.dumps(dict.fromkeys(TRACKING_INPUTS, True)),
                PICTURE_DAILY_CAP,
                now,
                now,
            ),
        )
        return self.get_member(member_id)

    def update_settings(
        self,
        actor: Actor,
        member_id: int,
        *,
        quiet_start: str | time | None = None,
        quiet_end: str | time | None = None,
        daily_limit: int | None = None,
        pda_enabled: bool | None = None,
        pda_strength: int | None = None,
        recovery_hours: float | None = None,
        tracking: dict[str, bool] | None = None,
        kind_costs: dict[str, float] | None = None,
        busy_times: Sequence[BusyTime] | None = None,
        phrasing: str | None = None,
        phrasing_notes: str | None = None,
        listen_first: bool | None = None,
        day_ends: int | None = None,  # F34j: 0 (midnight) to 4 am
        pronouns: str | None = None,  # F87
        first_surface: str | None = None,  # CH2: one they're on; "" for the usual
    ) -> Member:
        """Personal settings: only the member themselves (or SYSTEM) may change them."""
        self._require_self(actor, member_id)
        member = self.get_member(member_id)
        changes: dict[str, Any] = {}
        if quiet_start is not None:
            changes["quiet_start"] = parse_hhmm(quiet_start).strftime("%H:%M")
        if quiet_end is not None:
            changes["quiet_end"] = parse_hhmm(quiet_end).strftime("%H:%M")
        if daily_limit is not None:
            if not 0 <= daily_limit <= 50:
                raise InvalidValue("the daily message limit must be between 0 and 50")
            changes["daily_limit"] = daily_limit
        if pda_enabled is not None:
            changes["pda_enabled"] = int(pda_enabled)
        if pda_strength is not None:
            if not 0 <= pda_strength <= 3:
                raise InvalidValue("PDA shielding strength must be between 0 and 3")
            changes["pda_strength"] = pda_strength
        if recovery_hours is not None:
            if not 0.5 <= recovery_hours <= 72:
                raise InvalidValue("recovery speed must be between 0.5 and 72 hours")
            changes["recovery_hours"] = float(recovery_hours)
        if tracking is not None:
            unknown = set(tracking) - set(self.tracking_inputs())
            if unknown:
                raise InvalidValue(f"unknown tracking inputs: {', '.join(sorted(unknown))}")
            changes["tracking"] = json.dumps({**member.tracking, **tracking})
        if kind_costs is not None:
            for kind, multiplier in kind_costs.items():
                if kind not in TASK_KINDS:
                    raise InvalidValue(f"unknown task kind {kind!r}")
                if not 0.25 <= multiplier <= 4:
                    raise InvalidValue("a task-kind cost must be between 0.25 and 4")
            changes["kind_costs"] = json.dumps({**member.kind_costs, **kind_costs})
        if phrasing is not None:
            if phrasing not in PHRASING_STYLES:
                raise InvalidValue("phrasing is plain or gentle")
            changes["phrasing"] = phrasing
        if phrasing_notes is not None:
            if len(phrasing_notes) > MAX_PHRASING_NOTES:
                raise InvalidValue(f"phrasing notes are at most {MAX_PHRASING_NOTES} characters")
            changes["phrasing_notes"] = phrasing_notes.strip()
        if listen_first is not None:
            changes["listen_first"] = int(listen_first)
        if day_ends is not None:
            if not 0 <= day_ends <= 4:
                raise InvalidValue("a day ends at midnight or by 4 am")
            changes["day_ends"] = day_ends
        if pronouns is not None:
            _check_pronouns(pronouns)
            changes["pronouns"] = pronouns
        if first_surface is not None:
            if first_surface and first_surface not in member.channels:
                raise InvalidValue("Themi can only write first somewhere you chat with it")
            changes["first_surface"] = first_surface or None
        if busy_times is not None:
            changes["busy_times"] = json.dumps([_busy_json(b) for b in busy_times])
            if len(busy_times) > MAX_BUSY_TIMES:
                raise InvalidValue(f"at most {MAX_BUSY_TIMES} busy times")
        if changes:
            changes["updated_at"] = _iso(clock.now())
            changes["id"] = member_id
            assignments = ", ".join(f"{c} = :{c}" for c in changes if c != "id")
            self.db.execute(f"UPDATE members SET {assignments} WHERE id = :id", changes)
        return self.get_member(member_id)

    def set_menu_bar(self, actor: Actor, member_id: int, pages: Sequence[str] | None) -> Member:
        """The website's menu bar for this member (F28c): their own choice, at most
        MENU_BAR_MAX pages, each once; None goes back to the usual bar. Which pages exist
        and who may open them is the website's to check."""
        self._require_self(actor, member_id)
        if pages is not None:
            if len(pages) > MENU_BAR_MAX:
                raise InvalidValue(f"the bar holds {MENU_BAR_MAX} pages, and More")
            if len(set(pages)) != len(pages):
                raise InvalidValue("a page is on the bar once")
        self.db.execute(
            "UPDATE members SET menu_bar = ?, updated_at = ? WHERE id = ?",
            (
                None if pages is None else json.dumps(list(pages)),
                _iso(clock.now()),
                member_id,
            ),
        )
        return self.get_member(member_id)

    def _admin_count(self) -> int:
        return self.db.scalar("SELECT COUNT(*) FROM members WHERE role = 'admin'")

    def set_role(self, actor: Actor, member_id: int, role: Role) -> Member:
        self._require_admin(actor)
        member = self.get_member(member_id)
        if member.is_admin and role is not Role.ADMIN and self._admin_count() == 1:
            raise InvalidValue("the family needs at least one admin")
        self.db.execute(
            "UPDATE members SET role = ?, updated_at = ? WHERE id = ?",
            (role.value, _iso(clock.now()), member_id),
        )
        return self.get_member(member_id)

    def delete_member(self, actor: Actor, member_id: int) -> None:
        """Removes the member and, by cascade, their linked accounts, messages and invites."""
        self._require_admin(actor)
        member = self.get_member(member_id)
        if member.is_child:  # KM2: every guardian says yes first
            raise InvalidValue("removing a child needs every guardian's yes")
        for child in self.children_of(member_id):
            if len(self.guardians(child.id)) == 1:
                raise InvalidValue(f"{member.name} is {child.called}'s only guardian")
        if member.is_admin and self._admin_count() == 1:
            raise InvalidValue("the family needs at least one admin")
        self.db.execute("DELETE FROM members WHERE id = ?", (member_id,))

    # ----- invites ------------------------------------------------------------

    def create_invite(self, actor: Actor, member_id: int) -> str:
        """Returns a fresh code like `K7QM-3XRP`; any earlier unused code stops working."""
        self._require_admin(actor)
        self.get_member(member_id)
        self._refuse_child(member_id, "an invite code")
        raw = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(8))
        code = f"{raw[:4]}-{raw[4:]}"
        now = clock.now()
        with self.db.transaction():
            self.db.execute(
                "DELETE FROM invites WHERE member_id = ? AND used_at IS NULL", (member_id,)
            )
            self.db.execute(
                "INSERT INTO invites (code_hash, member_id, created_at, expires_at) "
                "VALUES (?, ?, ?, ?)",
                (_hash_code(code), member_id, _iso(now), _iso(now + INVITE_TTL)),
            )
        return code

    def invite_works(self, code: str) -> bool:
        """CH7: whether the code would still let someone in."""
        row = self.db.one(
            "SELECT expires_at FROM invites WHERE code_hash = ? AND used_at IS NULL",
            (_hash_code(code),),
        )
        return row is not None and _parse_dt(row["expires_at"]) > clock.now()

    def join_by_invite(self, code: str) -> Member | None:
        """CH7: who the code invites, for joining on the website: it's used up, with nothing
        paired. None when it doesn't work any more."""
        with self.db.transaction():
            if not self.invite_works(code):
                return None
            hashed = _hash_code(code)
            member_id = self.db.scalar(
                "SELECT member_id FROM invites WHERE code_hash = ?", (hashed,)
            )
            self.db.execute(
                "UPDATE invites SET used_at = ? WHERE code_hash = ?", (_iso(clock.now()), hashed)
            )
        return self.get_member(member_id)

    def redeem_invite(
        self, code: str, telegram_user_id: int | str, channel: str = TELEGRAM
    ) -> Member:
        """Pairs an account on a channel (a Telegram user id by default; SL2: a Slack user
        id with `channel="slack"`) with the invited member. Works once, within 24 hours."""
        now = clock.now()
        with self.db.transaction():
            row = self.db.one(
                "SELECT * FROM invites WHERE code_hash = ? AND used_at IS NULL",
                (_hash_code(code),),
            )
            if row is None or _parse_dt(row["expires_at"]) <= now:
                raise InviteError("that code isn't valid; ask an admin for a new one")
            existing = self.member_by_identity(channel, str(telegram_user_id))
            if existing is not None and existing.id != row["member_id"]:
                raise InviteError("this account is already paired with someone else")
            self.db.execute(
                "UPDATE invites SET used_at = ? WHERE code_hash = ?", (_iso(now), row["code_hash"])
            )
            self.set_identity(row["member_id"], channel, str(telegram_user_id))  # CR20a2
            self.db.execute(
                "UPDATE members SET updated_at = ? WHERE id = ?", (_iso(now), row["member_id"])
            )
        return self.get_member(row["member_id"])

    # ----- linked accounts ----------------------------------------------------

    def add_linked_account(
        self,
        actor: Actor,
        member_id: int,
        provider: str,
        address: str,
        refresh_token: Secret,
        *,
        uses: Iterable[str] = ("mail",),
        kind: str = "oauth",
    ) -> LinkedAccount:
        """`refresh_token`: what it signs in with, whatever the kind (a password, a link)."""
        self._require_self(actor, member_id)
        self.get_member(member_id)
        self._refuse_child(member_id, "a linked account")
        if not SERVICE_NAME.fullmatch(provider) or kind not in SIGN_INS:
            raise InvalidValue(f"unknown kind of account: {provider!r}, {kind!r}")
        address = address.strip().lower()
        if kind != "link" and "@" not in address:  # IN10a: a link belongs to no address
            raise InvalidValue(f"{address!r} doesn't look like an email address")
        if self.db.one(
            "SELECT 1 FROM linked_accounts WHERE provider = ? AND address = ?", (provider, address)
        ):
            raise InvalidValue(f"{address} is already linked")
        account_id = self.db.execute(
            "INSERT INTO linked_accounts (member_id, provider, kind, address, refresh_token, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                member_id, provider, kind, address, self._cipher.encrypt(refresh_token),
                _iso(clock.now()),
            ),
        )  # fmt: skip
        self.set_account_uses(account_id, uses)
        return self.get_linked_account(account_id)

    def get_linked_account(self, account_id: int) -> LinkedAccount:
        row = self.db.one("SELECT * FROM linked_accounts WHERE id = ?", (account_id,))
        if row is None:
            raise NotFound(f"no linked account with id {account_id}")
        return _account_from_row(row, self._uses(account_id))

    def _uses(self, account_id: int) -> dict[str, bool]:
        rows = self.db.query(
            "SELECT use, switched_on FROM account_uses WHERE account_id = ? ORDER BY use",
            (account_id,),
        )
        return {r["use"]: bool(r["switched_on"]) for r in rows}

    def set_account_uses(self, account_id: int, uses: Iterable[str]) -> None:
        """What the latest link allows. A use it had keeps its switch and its place; one it
        no longer allows is forgotten; a new one starts switched on."""
        wanted = set(uses)
        with self.db.transaction():
            for use in set(self._uses(account_id)) - wanted:
                self.db.execute(
                    "DELETE FROM account_uses WHERE account_id = ? AND use = ?", (account_id, use)
                )
            for use in sorted(wanted):
                self.db.execute(
                    "INSERT OR IGNORE INTO account_uses (account_id, use) VALUES (?, ?)",
                    (account_id, use),
                )

    def switch_account_use(
        self, actor: Actor, account_id: int, use: str, on: bool
    ) -> LinkedAccount:
        """One use of it on or off (its calendar without its mail)."""
        account = self.get_linked_account(account_id)
        self._require_self(actor, account.member_id)
        self.db.execute(
            "UPDATE account_uses SET switched_on = ? WHERE account_id = ? AND use = ?",
            (int(on), account_id, use),
        )
        return self.get_linked_account(account_id)

    def retire_account(self, actor: Actor, account_id: int) -> LinkedAccount:
        """No longer read or written, with everything learned from it kept: someone moved to
        another service. Linking it again brings it back; unlinking still deletes it."""
        account = self.get_linked_account(account_id)
        self._require_self(actor, account.member_id)
        self.db.execute(
            "UPDATE linked_accounts SET enabled = 0, retired_at = ? WHERE id = ?",
            (_iso(clock.now()), account_id),
        )
        return self.get_linked_account(account_id)

    def linked_accounts(self, member_id: int) -> list[LinkedAccount]:
        rows = self.db.query(
            "SELECT * FROM linked_accounts WHERE member_id = ? ORDER BY id", (member_id,)
        )
        return [_account_from_row(r, self._uses(r["id"])) for r in rows]

    def refresh_token(self, account_id: int) -> Secret:
        row = self.db.one("SELECT refresh_token FROM linked_accounts WHERE id = ?", (account_id,))
        if row is None:
            raise NotFound(f"no linked account with id {account_id}")
        return self._cipher.decrypt(row["refresh_token"])

    def replace_refresh_token(self, account_id: int, refresh_token: Secret) -> None:
        self.get_linked_account(account_id)
        self.db.execute(
            "UPDATE linked_accounts SET refresh_token = ? WHERE id = ?",
            (self._cipher.encrypt(refresh_token), account_id),
        )

    def set_account_servers(self, account_id: int, servers: Mapping[str, str]) -> None:
        """IN8c: how it's reached, as its owner typed it."""
        self.db.execute(
            "UPDATE linked_accounts SET servers = ? WHERE id = ?",
            (json.dumps(dict(servers), sort_keys=True), account_id),
        )

    def set_linked_account_scopes(self, account_id: int, scopes: list[str]) -> None:
        """What Google granted at the latest link."""
        self.db.execute(
            "UPDATE linked_accounts SET scopes = ? WHERE id = ?",
            (json.dumps(sorted(set(scopes))), account_id),
        )

    def update_linked_account(
        self,
        actor: Actor,
        account_id: int,
        *,
        watched: bool | None = None,
        urgent_senders: list[str] | None = None,
    ) -> LinkedAccount:
        """A member's own inbox settings: whether it's watched, and its urgent senders."""
        account = self.get_linked_account(account_id)
        self._require_self(actor, account.member_id)
        if watched is not None:
            self.switch_account_use(actor, account_id, "mail", watched)
        if urgent_senders is not None:
            patterns = []
            for raw in urgent_senders:
                if not raw.strip():
                    continue
                pattern = sender_pattern(raw)
                if pattern not in patterns:
                    patterns.append(pattern)
            self.db.execute(
                "UPDATE linked_accounts SET urgent_senders = ? WHERE id = ?",
                (json.dumps(patterns), account_id),
            )
        return self.get_linked_account(account_id)

    def linked_account_by_address(self, provider: str, address: str) -> LinkedAccount | None:
        row = self.db.one(
            "SELECT * FROM linked_accounts WHERE provider = ? AND address = ?",
            (provider, address.strip().lower()),
        )
        return _account_from_row(row, self._uses(row["id"])) if row else None

    def set_linked_account_enabled(self, account_id: int, enabled: bool) -> None:
        """Off when Google stops accepting the token; on again after a fresh link.

        Turning it back on clears the readers' backoff and its "link again" alert, and brings
        a retired one back.
        """
        self.get_linked_account(account_id)
        if enabled:
            self.db.execute(
                "UPDATE linked_accounts SET enabled = 1, alerted_at = NULL, retired_at = NULL, "
                "lost_at = NULL WHERE id = ?",
                (account_id,),
            )
            self.db.execute(
                "UPDATE account_uses SET poll_after = NULL, poll_failures = 0, "
                "failing_since = NULL WHERE account_id = ?",
                (account_id,),
            )
        else:
            self.db.execute(
                "UPDATE linked_accounts SET enabled = 0, lost_at = COALESCE(lost_at, ?) "
                "WHERE id = ?",
                (_iso(clock.now()), account_id),
            )

    # How the reading of an account is going (AR8d; `themi.mail.hub`). IN2:
    # each use apart, so mail that doesn't answer never holds up its calendar.

    def account_reading(self, account_id: int, use: str = "mail") -> Reading:
        row = self.db.one(
            "SELECT place, last_synced_at, poll_failures, failing_since FROM account_uses "
            "WHERE account_id = ? AND use = ?",
            (account_id, use),
        )
        if row is None:
            return Reading()
        last = row["last_synced_at"]
        since = row["failing_since"]
        return Reading(
            row["place"],
            _parse_dt(last) if last else None,
            row["poll_failures"],
            _parse_dt(since) if since else None,
        )

    def account_synced(self, account_id: int, next_at: datetime, use: str = "mail") -> None:
        self.db.execute(
            "UPDATE account_uses SET last_synced_at = ?, poll_after = ?, poll_failures = 0, "
            "failing_since = NULL WHERE account_id = ? AND use = ?",
            (_iso(clock.now()), _iso(next_at), account_id, use),
        )

    def account_sync_failed(self, account_id: int, retry_at: datetime, use: str = "mail") -> None:
        """One more failure in a row, and not asked again until `retry_at`."""
        self.db.execute(
            "UPDATE account_uses SET poll_failures = poll_failures + 1, poll_after = ?, "
            "failing_since = COALESCE(failing_since, ?) WHERE account_id = ? AND use = ?",
            (_iso(retry_at), _iso(clock.now()), account_id, use),
        )

    def account_synced_to(self, account_id: int, place: str, use: str = "mail") -> None:
        """Where the reader left off: Gmail's history id, or whatever the service has."""
        self.db.execute(
            "UPDATE account_uses SET place = ? WHERE account_id = ? AND use = ?",
            (place, account_id, use),
        )

    def account_loss_told(self, account_id: int) -> None:
        """Its owner heard it needs linking again; linking it clears this."""
        self.db.execute(
            "UPDATE linked_accounts SET alerted_at = ? WHERE id = ?",
            (_iso(clock.now()), account_id),
        )

    def account_loss_known(self, account_id: int) -> bool:
        return bool(
            self.db.scalar("SELECT alerted_at FROM linked_accounts WHERE id = ?", (account_id,))
        )

    def account_tabs_learned(self, account_id: int, tabs: dict[str, bool]) -> None:
        """Which inbox tabs the account shows apart from the main one, as of now."""
        self.db.execute(
            "UPDATE linked_accounts SET tabs = ?, tabs_checked_at = ? WHERE id = ?",
            (json.dumps(tabs, sort_keys=True), _iso(clock.now()), account_id),
        )

    def remove_linked_account(self, actor: Actor, account_id: int) -> None:
        account = self.get_linked_account(account_id)
        self._require_self(actor, account.member_id)
        for ask in self.before_removing:
            ask(account)
        self.db.execute("DELETE FROM linked_accounts WHERE id = ?", (account_id,))

    # ----- devices ------------------------------------------------------------

    def add_device(
        self,
        actor: Actor,
        provider: str,
        external_id: str,
        name: str,
        appliance: str | None = None,
        credentials: Secret | None = None,
    ) -> Device:
        self._require_admin(actor)
        if not SERVICE_NAME.fullmatch(provider):
            raise InvalidValue(f"unknown device provider {provider!r}")
        _validate_appliance(appliance)
        kept = self._cipher.encrypt(credentials) if credentials is not None else None
        with self.db.transaction():
            self.db.execute(
                f"INSERT INTO device_sources ({SOURCE_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?)",
                (provider, external_id, name.strip(), appliance, kept, _iso(clock.now())),
            )
            return self._device_of(self._source_row(provider, external_id))

    def get_device(self, device_id: int) -> Device:
        found = next((d for d in self.list_devices() if d.id == device_id), None)
        if found is None:
            raise NotFound(f"no device with id {device_id}")
        return found

    def list_devices(self) -> list[Device]:
        rows = self.db.query("SELECT * FROM devices ORDER BY id")
        names = household_names((r["id"], r["name"], r["external_id"]) for r in rows)
        return [_device_from_row(r, names[r["id"]]) for r in rows]

    def set_device_appliance(self, actor: Actor, device_id: int, appliance: str | None) -> Device:
        self._require_admin(actor)
        _validate_appliance(appliance)
        self.get_device(device_id)
        self.db.execute("UPDATE devices SET appliance = ? WHERE id = ?", (appliance, device_id))
        self.db.execute(
            "UPDATE device_sources SET appliance = ? WHERE device_id = ?", (appliance, device_id)
        )
        return self.get_device(device_id)

    def device_credentials(self, device_id: int) -> Secret | None:
        row = self.db.one("SELECT credentials FROM devices WHERE id = ?", (device_id,))
        if row is None:
            raise NotFound(f"no device with id {device_id}")
        return self._cipher.decrypt(row["credentials"]) if row["credentials"] else None

    def remove_device(self, actor: Actor, device_id: int) -> None:
        self._require_admin(actor)
        self.db.execute("DELETE FROM devices WHERE id = ?", (device_id,))

    # ----- the ways a device can be read (IN16c) -------------------------------

    def device_sources(self) -> list[DeviceSource]:
        rows = self.db.query("SELECT * FROM device_sources ORDER BY id")
        return [_source_from_row(r) for r in rows]

    def add_waiting_source(
        self, actor: Actor, provider: str, external_id: str, name: str, appliance: str
    ) -> None:
        """A machine that may be one the household has: nothing reads it until an admin says."""
        self._require_admin(actor)
        if not SERVICE_NAME.fullmatch(provider):
            raise InvalidValue(f"unknown device provider {provider!r}")
        _validate_appliance(appliance)
        self.db.execute(
            f"INSERT INTO device_sources ({SOURCE_COLUMNS}) VALUES (?, ?, ?, ?, NULL, ?)",
            (provider, external_id, name.strip(), appliance, _iso(clock.now())),
        )

    def source_waits(self, actor: Actor, device_id: int, appliance: str) -> None:
        """A device nobody had said what it is turns out to be `appliance`, which the household
        has already: it's a machine to ask about, not a second device."""
        self._require_admin(actor)
        _validate_appliance(appliance)
        with self.db.transaction():
            self.db.execute(
                "UPDATE device_sources SET device_id = NULL, appliance = ? WHERE device_id = ?",
                (appliance, device_id),
            )
            self.db.execute("DELETE FROM devices WHERE id = ?", (device_id,))

    def source_is(self, actor: Actor, source_id: int, device_id: int) -> Device:
        """ "Yes, it's that one": kept as another way to read it, which nothing does yet."""
        self._require_admin(actor)
        source, device = self._waiting(source_id), self.get_device(device_id)
        if source["appliance"] != device.appliance:
            raise InvalidValue(f"{source['name']} isn't the same kind of machine as {device.name}")
        self.db.execute(
            "UPDATE device_sources SET device_id = ? WHERE id = ?", (device_id, source_id)
        )
        return device

    def source_is_new(self, actor: Actor, source_id: int) -> Device:
        """ "No, it's another one": a device of its own."""
        self._require_admin(actor)
        with self.db.transaction():
            return self._device_of(self._waiting(source_id))

    def source_apart(self, actor: Actor, source_id: int) -> None:
        """A machine said to be one they have, by mistake: to ask about again."""
        self._require_admin(actor)
        source, device = self._linked_source(source_id)
        if (source["provider"], source["external_id"]) == (device.provider, device.external_id):
            raise InvalidValue(f"{device.name} is read from that one now")
        self.db.execute("UPDATE device_sources SET device_id = NULL WHERE id = ?", (source_id,))

    def use_device_source(self, actor: Actor, source_id: int) -> Device:
        """Read the device this way from now on. It keeps its id and its name, so everything
        known about it stays; the way it was read stays linked."""
        self._require_admin(actor)
        source, device = self._linked_source(source_id)
        _read_from(self.db, device.id, device.name, source)
        return self.get_device(device.id)

    def _source_row(self, provider: str, external_id: str) -> dict[str, Any]:
        row = self.db.one(
            "SELECT * FROM device_sources WHERE provider = ? AND external_id = ?",
            (provider, external_id),
        )
        assert row is not None
        return row

    def _waiting(self, source_id: int) -> dict[str, Any]:
        row = self.db.one(
            "SELECT * FROM device_sources WHERE id = ? AND device_id IS NULL", (source_id,)
        )
        if row is None:
            raise NotFound("that machine isn't waiting for an answer any more")
        return row

    def _linked_source(self, source_id: int) -> tuple[dict[str, Any], Device]:
        row = self.db.one(
            "SELECT * FROM device_sources WHERE id = ? AND device_id IS NOT NULL", (source_id,)
        )
        if row is None:
            raise NotFound("that isn't a way to read one of the household's machines any more")
        return row, self.get_device(row["device_id"])

    def _device_of(self, source: dict[str, Any]) -> Device:
        """A device made from its first source."""
        device_id = self.db.execute(
            f"INSERT INTO devices ({SOURCE_COLUMNS}) SELECT {SOURCE_COLUMNS} "
            "FROM device_sources WHERE id = ?",
            (source["id"],),
        )
        self.db.execute(
            "UPDATE device_sources SET device_id = ? WHERE id = ?", (device_id, source["id"])
        )
        return self.get_device(device_id)

    # ----- message log --------------------------------------------------------

    def log_message(
        self,
        member_id: int,
        direction: Direction,
        text: str,
        kind: str = "chat",
        telegram_message_id: int | None = None,
    ) -> int:
        return self.db.execute(
            "INSERT INTO message_log (member_id, direction, text, kind, telegram_message_id, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (member_id, direction, text, kind, telegram_message_id, _iso(clock.now())),
        )

    def set_aside(self, member_id: int, text: str) -> None:
        """BO3: their latest message, if it's this one, is kept out of the journal, reports
        and later turns: its kind becomes "aside"."""
        self.db.execute(
            "UPDATE message_log SET kind = 'aside' WHERE id = (SELECT id FROM message_log "
            "WHERE member_id = ? AND direction = 'in' AND text = ? ORDER BY id DESC LIMIT 1)",
            (member_id, text),
        )

    def recent_messages(self, member_id: int, limit: int = 20) -> list[LoggedMessage]:
        """The member's last `limit` messages, oldest first."""
        rows = self.db.query(
            "SELECT * FROM (SELECT * FROM message_log WHERE member_id = ? "
            "ORDER BY created_at DESC, id DESC LIMIT ?) ORDER BY created_at, id",
            (member_id, limit),
        )
        return [
            LoggedMessage(
                id=r["id"],
                member_id=r["member_id"],
                direction=r["direction"],
                text=r["text"],
                kind=r["kind"],
                telegram_message_id=r["telegram_message_id"],
                created_at=_parse_dt(r["created_at"]),
            )
            for r in rows
        ]


def forget_devices(db: Database, provider: str, external_id: str | None = None) -> None:
    """AR8c: an account unlinked: its maker's devices go with it (their connector's
    `unlink`, after the page checked who's asking). IN16c: except one that can be read another
    way, which it is from now on. `external_id`: only that one."""
    if not SERVICE_NAME.fullmatch(provider):
        raise InvalidValue(f"unknown device provider {provider!r}")
    with db.transaction():
        which, values = "provider = ?", (provider,)
        if external_id is not None:
            which, values = f"{which} AND external_id = ?", (*values, external_id)
        db.execute(f"DELETE FROM device_sources WHERE {which}", values)
        for row in db.query(f"SELECT * FROM devices WHERE {which}", values):
            other = db.one(
                "SELECT * FROM device_sources WHERE device_id = ? ORDER BY id LIMIT 1", (row["id"],)
            )
            if other is not None:
                name = without_serial(row["name"], row["external_id"])
                _read_from(db, row["id"], name, other)
        db.execute(f"DELETE FROM devices WHERE {which}", values)


def _read_from(db: Database, device_id: int, name: str, source: dict[str, Any]) -> None:
    """`name`: what it's called at home, since its maker's serial number goes with the id."""
    db.execute(
        "UPDATE devices SET provider = ?, external_id = ?, credentials = ?, name = ? WHERE id = ?",
        (source["provider"], source["external_id"], source["credentials"], name, device_id),
    )


def sender_pattern(raw: str) -> str:
    """An address, or `@domain` ("bank.example" means the whole domain)."""
    pattern = raw.strip().lower()
    if not (pattern.startswith("@") or "@" in pattern):
        pattern = f"@{pattern}"
    if pattern.startswith("@"):
        valid = "." in pattern and " " not in pattern and pattern.count("@") == 1
    else:
        valid = bool(EMAIL_PATTERN.fullmatch(pattern))
    if not valid:
        raise InvalidValue(f"{raw.strip()!r} isn't an email address or domain")
    return pattern


def _validate_timezone(name: str) -> None:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InvalidValue(f"{name!r} isn't a timezone name like America/Los_Angeles") from exc


def _validate_appliance(appliance: str | None) -> None:
    if appliance is not None and appliance not in APPLIANCES:
        raise InvalidValue(f"unknown appliance {appliance!r}; expected one of {APPLIANCES}")
