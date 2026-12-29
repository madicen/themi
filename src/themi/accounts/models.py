"""Typed records for the family, its members and what they've linked."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time
from enum import StrEnum
from typing import Literal

from themi.accounts.spoken import DEFAULT, FORMS, spoken

Direction = Literal["in", "out"]


class Role(StrEnum):
    ADMIN = "admin"
    MEMBER = "member"


class MemberKind(StrEnum):
    """KM1: who a household member is to Themi. Every member before the Children plan is an
    adult. A child is a profile the guardians run (no login, no channels, no energy read); a
    young adult is the child's own account from the Teen stage."""

    ADULT = "adult"
    CHILD = "child"
    YOUNG_ADULT = "young_adult"


# Inputs the energy engine may watch about a person. Each can be switched off.
TRACKING_INPUTS = ("text_notes", "message_timing", "device_activity", "calendar", "reactions")


@dataclass(frozen=True)
class TrackingInput:
    """EM3: a switch a module declares for an input of its own (`AccountStore.declare_input`).
    `words`: the line on the settings page and in /tracking; `short`: in its button."""

    name: str
    words: str
    short: str


@dataclass(frozen=True)
class Workspace:
    """CR9: what a Themi serves: a family, a person's work, a tutoring family. Its template
    says which modules, roles and persona it has."""

    name: str
    timezone: str
    created_at: datetime
    task_owners: dict[str, int] = field(default_factory=dict, hash=False)  # kind -> member id
    handover_cost: float = 10.0
    template: str = "family"


Family = Workspace  # CR9: the name every caller used; a family is a workspace


DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(frozen=True)
class BusyTime:
    """A weekly window when Themi holds its own messages, like quiet hours (e.g. work)."""

    days: tuple[int, ...]  # 0 is Monday
    start: time
    end: time  # same day, after start; nights are what quiet hours are for

    def covers(self, local: datetime) -> bool:
        return local.weekday() in self.days and self.start <= local.time() < self.end

    def label(self) -> str:
        days = sorted(self.days)
        if len(days) > 2 and days == list(range(days[0], days[-1] + 1)):
            named = f"{DAY_NAMES[days[0]]}-{DAY_NAMES[days[-1]]}"
        else:
            named = ", ".join(DAY_NAMES[d] for d in days)
        return f"{named} {self.start:%H:%M}-{self.end:%H:%M}"


@dataclass(frozen=True)
class Member:
    id: int
    name: str
    role: Role
    telegram_user_id: int | None
    quiet_start: time
    quiet_end: time
    daily_limit: int
    pda_enabled: bool
    pda_strength: int
    recovery_hours: float
    tracking: dict[str, bool] = field(hash=False)
    created_at: datetime
    kind_costs: dict[str, float] = field(default_factory=dict, hash=False)
    email: str | None = None  # Google sign-in address for the website
    busy_times: tuple[BusyTime, ...] = ()
    phrasing: str = "plain"  # plain (say it straight) or gentle (indirect, low-key), idea #12
    phrasing_notes: str = ""  # their own words on how they like things said
    listen_first: bool = True  # feelings get listening; ask before problem-solving (F22e)
    day_ends: int = 0  # F34j: their day rolls over at this hour after midnight (0 to 4)
    # The website's menu bar, in order (F28c): paths, at most MENU_BAR_MAX; None: the usual.
    menu_bar: tuple[str, ...] | None = None
    # CM1a: talk with a plain chat model; a background pass picks out tasks (CM1b).
    # CR20b: the channels they're on ("telegram", "web_chat"), from member_identities.
    channels: tuple[str, ...] = ()
    first_surface: str | None = None  # CH2: where Themi writes to them first; None: a phone
    kind: MemberKind = MemberKind.ADULT  # KM1
    nickname: str = ""  # KM1: what the family calls them ("Allie"); empty: their name
    pronouns: str = DEFAULT  # F87: she, he or they

    @property
    def is_child(self) -> bool:
        return self.kind is MemberKind.CHILD

    @property
    def called(self) -> str:
        return self.nickname or self.name

    def spoken(self, text: str) -> str:
        """F87: Themi's own text, written with "she", in this person's pronouns."""
        return spoken(text, self.pronouns)

    @property
    def reachable(self) -> bool:
        """Themi can write to them on some channel (CR20b; Telegram only, before)."""
        return bool(self.channels)

    def kind_cost(self, kind: str) -> float:
        return self.kind_costs.get(kind, 1.0)

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN

    def tracks(self, input_name: str) -> bool:
        return self.tracking.get(input_name, True)


@dataclass(frozen=True)
class Child:
    """KM1: a child in the household. The birth date is health data: encrypted at rest, kept
    out of `repr` (and so out of logs), shown only to guardians. Age is worked out from it,
    never stored."""

    id: int
    name: str
    nickname: str
    birth_date: date = field(repr=False)
    created_at: datetime
    pronouns: str = DEFAULT  # F87: a guardian sets it

    @property
    def called(self) -> str:
        return self.nickname or self.name

    def spoken(self, text: str, *, either: bool = False) -> str:
        """F87: Themi's own text, written with "she", in this child's pronouns (`either`: text
        that may say "he" too)."""
        return spoken(text, self.pronouns, either=either)

    @property
    def their(self) -> str:
        """F87: "her", "his" or "their", before a word that isn't Themi's own."""
        return FORMS[self.pronouns]["pos"]

    def age_months(self, on: date) -> int:
        """Whole months old on `on` (0 before the first month-day)."""
        months = (on.year - self.birth_date.year) * 12 + on.month - self.birth_date.month
        if on.day < self.birth_date.day:
            months -= 1
        return max(months, 0)

    def age_words(self, on: date) -> str:
        """Whole months under 2 ("4 months"), years from 2 ("3 years")."""
        months = self.age_months(on)
        if months < 24:
            return "1 month" if months == 1 else f"{months} months"
        return f"{months // 12} years"


@dataclass(frozen=True)
class ChildChange:
    """KM2: removing a child, or one of her guardians, waiting for every guardian's yes."""

    id: int
    child_id: int
    change: Literal["remove_child", "remove_guardian"]
    adult_id: int | None  # the guardian to remove
    asked_by: int
    asked_at: datetime
    said_yes: tuple[int, ...]  # the guardians who have agreed, the asker first


@dataclass(frozen=True)
class LinkedAccount:
    """IN2: one sign-in at a service, and what it's used for, each use switched on alone."""

    id: int
    member_id: int
    provider: str  # "google"
    address: str
    labels: tuple[str, ...]
    enabled: bool
    created_at: datetime
    urgent_senders: tuple[str, ...] = ()  # addresses or @domains that always count as urgent
    scopes: tuple[str, ...] = ()  # what Google granted at the latest link
    kind: str = "oauth"  # how it signs in: "oauth", "password" or "link"
    uses: Mapping[str, bool] = field(default_factory=dict[str, bool])  # "mail": switched on
    retired_at: datetime | None = None  # no longer read or written; everything's kept
    lost_at: datetime | None = None  # IN7: when its sign-in was refused
    # IN8c: how it's reached, for a service its owner typed in, and what was found there
    servers: Mapping[str, str] = field(default_factory=dict[str, str])

    @property
    def retired(self) -> bool:
        return self.retired_at is not None

    @property
    def has_mail(self) -> bool:
        return "mail" in self.uses

    @property
    def watched(self) -> bool:
        """Whether Themi reads its mail."""
        return self.uses.get("mail", False)

    def used_for(self, use: str) -> bool:
        """Whether Themi may use it for this now: linked, not retired, and switched on."""
        return self.enabled and not self.retired and self.uses.get(use, False)

    def allows(self, *scopes: str) -> bool:
        return all(scope in self.scopes for scope in scopes)

    def is_urgent_sender(self, address: str) -> bool:
        return any(sender_matches(pattern, address) for pattern in self.urgent_senders)


@dataclass(frozen=True)
class Reading:
    """Where the reader of one use of an account left off."""

    place: str | None = None
    last_synced_at: datetime | None = None
    failures: int = 0
    failing_since: datetime | None = None  # IN7: no answer since then


def sender_matches(pattern: str, address: str) -> bool:
    """An exact address, or `@domain`, which covers its subdomains too."""
    address = address.strip().lower()
    if pattern.startswith("@"):
        return address.endswith(pattern) or address.endswith(f".{pattern[1:]}")
    return address == pattern


@dataclass(frozen=True)
class Device:
    id: int
    provider: str
    external_id: str
    name: str  # F101j: what it's called at home, without the maker's serial number
    appliance: str | None
    created_at: datetime
    maker_name: str = ""  # as the maker's app has it


@dataclass(frozen=True)
class DeviceSource:
    """IN16c: one way a device can be read. The device has the chosen one's provider and id."""

    id: int
    device_id: int | None  # None until an admin says whether it's one they already have
    provider: str
    external_id: str
    name: str  # as this service has it
    appliance: str | None


@dataclass(frozen=True)
class LoggedMessage:
    id: int
    member_id: int
    direction: Direction
    text: str
    kind: str
    telegram_message_id: int | None
    created_at: datetime
