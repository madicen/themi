"""IN5: the calendar hub and its reader as modules. The hub has no switch: it's on whenever a
calendar service (Google Calendar) is. The reader needs a service, never a certain one."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from pathlib import Path
from typing import ClassVar

from pydantic import field_validator

from themi import calendars
from themi.accounts import AccountStore, InvalidValue
from themi.accounts.connections import (
    FASTMAIL,
    OTHER_CALENDAR,
    Connections,
    NoAnswer,
    Service,
    Try,
    WrongPassword,
)
from themi.accounts.household import HouseholdSettings
from themi.accounts.setting import setting
from themi.calendars import (
    AccessLost,
    CalendarError,
    CalendarHub,
    CalendarReader,
    HouseholdCalendar,
)
from themi.calendars.caldav import (
    AtHome,
    CalDavService,
    LeadsElsewhere,
    NoCalendars,
    typed_address,
)
from themi.calendars.carry import CATEGORY as CARRY_CATEGORY
from themi.calendars.carry import CalendarCarry
from themi.calendars.links import KIND, NAME, CalendarLinks
from themi.calendars.out import CalendarOut
from themi.channels.kinds import COMPANY, MessageKind
from themi.core import keys
from themi.energy import EnergyModel
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, Outside, icons
from themi.modules.groups import BEHIND_THE_SCENES, CALENDAR
from themi.outside import host_of
from themi.public import Public, resolve
from themi.storage.secrets import Secret
from themi.web import calendar_link_pages, calendar_out_pages, calendar_pages


class CalendarsModule(Module):
    name = "calendars"
    title = "Calendars"
    group = BEHIND_THE_SCENES
    icon = icons.WEEK
    summary = "Reads the calendar services, for everything that asks what's on."
    outside = STAYS_HOME
    migrations = Path(calendars.__file__).parent / "schema"
    ownership = own.tables(  # MG1
        {
            "calendar_written": own.local_via("linked_accounts", "account_id"),
            "calendar_out": own.local("made_by"),
            "calendar_carried": own.local_via("linked_accounts", "old_account"),
        }
    )
    actions = (CARRY_CATEGORY,)
    own_screen_only = (CARRY_CATEGORY,)  # CH4: their own events

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        hub = ctx.provide(CalendarHub(s.store))
        calendar = ctx.provide(HouseholdCalendar(s.store, hub))
        ctx.accounts_section(  # CR17a: under Household connections, once a service can write
            "accounts/family_calendar.html",
            60,
            values=calendar_pages.values(calendar),
            routes=calendar_pages.routes,
            household=True,
            problems=calendar_pages.problems(s, calendar),
        )
        carry = CalendarCarry(s, ctx.scheduler)  # IN15
        carry.install()
        ctx.periodic("calendars.carry", timedelta(hours=1), carry.run)
        out = ctx.provide(CalendarOut(s.store, hub, calendar, lambda: s.site_url))
        ctx.accounts_section(  # IN10b
            "accounts/calendar_out.html",
            61,
            values=calendar_out_pages.values(out),
            routes=lambda kit: calendar_out_pages.routes(kit, out),
            household=True,
        )


LINK = Service(
    NAME, "A calendar by its link", "For a school, a team or a workplace", 90,
    go="/accounts#calendar-links", own_section=True,
)  # fmt: skip


class CalendarLinksModule(Module):
    """IN10a: a school's, a team's or a work calendar, read by its link."""

    name = "calendar_links"
    message_kinds = (
        # That one can't be read any more: about Themi's own plumbing, so it teaches nothing
        MessageKind(KIND, "neither", held_by=(*COMPANY, "burnout"), private=True),
    )
    title = "Calendars by link"
    group = CALENDAR
    icon = icons.LINK
    summary = "Reads a school, team or work calendar from its link, and shows it with yours."
    outside = Outside("the site each calendar is on")
    kind = "connector"
    aliases = ("ics", "ical", "webcal", "subscribe", "school calendar")
    requires = ("calendars",)
    optional = ("calendar_busy",)  # what reads them; without it there's nothing to add
    provides = "calendars"
    reads_only = True
    website = "Each person adds theirs on Accounts, under Calendars by link."
    migrations = Path(calendars.__file__).parent / "links_schema"
    ownership = own.tables(  # MG1
        {"calendar_links": own.local_via("linked_accounts", "account_id")}
    )

    def __init__(self, public: Public | None = None) -> None:
        self.public = public  # the fake's, in tests

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        links = ctx.provide(CalendarLinks(s.store, s.outbox, self.public))
        ctx.get(CalendarHub).register(links)
        if ctx.maybe(keys.calendars) is not None:  # IN7: on "Add an account"
            ctx.get(Connections).offer(LINK)
        ctx.accounts_section(
            "accounts/calendar_links.html",
            15,
            values=calendar_link_pages.values(s, links),
            routes=lambda kit: calendar_link_pages.routes(kit, links),
            problems=calendar_link_pages.problems(links),
        )


AT_HOME = (
    "{server} is on your home network. If that's right, an admin can allow it first: Settings, "
    "Calendar servers at home."
)
ELSEWHERE = (
    "That address leads to {server}, which didn't get your password. If that's right, enter "
    "{server} as the address."
)
NONE_THERE = "Themi couldn't find any calendars at that address, so nothing was saved."


class HomeCalendarSettings(HouseholdSettings):
    """IN9a: an admin's yes to a calendar server inside the house."""

    module: ClassVar[str] = "caldav"
    row_title: ClassVar[str] = "Calendar servers at home"
    servers_at_home: tuple[str, ...] = setting(
        (), "Calendar servers at home",
        "One per line, by name. Themi doesn't connect to any other calendar server on your "
        "network.",
    )  # fmt: skip

    def said(self) -> str:
        return ", ".join(self.servers_at_home) or "None"

    @field_validator("servers_at_home")
    @classmethod
    def _names(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(s.strip().lower().rstrip(".") for s in value if s.strip())


def tries(service: CalDavService) -> Try:
    async def tried(address: str, password: Secret, typed: Mapping[str, str]) -> Mapping[str, str]:
        kept: dict[str, str] = {}
        if not service.start:
            kept["calendars"] = typed_address(typed.get("calendars", ""))
            if name := typed.get("name", "").strip():
                kept["name"] = name
        start = kept.get("calendars", service.start)
        try:
            await service.try_password(address, password, start, kept.get("name", ""))
        except AccessLost:
            raise WrongPassword from None
        except AtHome:
            raise InvalidValue(AT_HOME.format(server=host_of(start))) from None
        except LeadsElsewhere as exc:
            raise InvalidValue(ELSEWHERE.format(server=exc.host)) from None
        except NoCalendars:
            raise InvalidValue(NONE_THERE) from None
        except CalendarError:
            raise NoAnswer from None
        return kept

    return tried


def or_at_home(store: AccountStore, given: Public | None) -> Public:
    """What's public, and the servers at home that an admin said yes to."""
    public = given or Public(resolve)
    return Public(
        public.resolver, public.transport,
        lambda: store.household(HomeCalendarSettings).servers_at_home,
    )  # fmt: skip


class CalDavModule(Module):
    """IN9a, IN9b: calendars at Fastmail, and at any other service with CalDAV."""

    name = "caldav"
    title = "Fastmail and other calendars"
    group = CALENDAR
    icon = icons.CLOUD
    summary = "Reads and writes calendars at Fastmail and other CalDAV services."
    outside = Outside("Fastmail or another calendar service, for the calendars people link there")
    kind = "connector"
    aliases = ("caldav", "fastmail", "nextcloud")
    requires = ("calendars",)
    provides = "calendars"
    household = HomeCalendarSettings
    website = "Each person adds their account on Accounts (/accounts), with an app password."

    def __init__(self, public: Public | None = None) -> None:
        self.public = public  # the fake's, in tests

    def install(self, ctx: ModuleContext) -> None:
        store, connections = ctx.services.store, ctx.get(Connections)
        given, ours = self.public or Public(resolve), or_at_home(store, self.public)
        for service, made in (
            (FASTMAIL, CalDavService(
                FASTMAIL.name, "Fastmail calendar", "Fastmail", store.refresh_token, given,
                start="https://caldav.fastmail.com/", domain="fastmail.com",
            )),
            (OTHER_CALENDAR, CalDavService(
                OTHER_CALENDAR.name, "the calendar", "the calendar service", store.refresh_token,
                ours,
            )),
        ):  # fmt: skip
            ctx.get(CalendarHub).register(made)
            connections.offer(service, "calendar", tries(made))


class CalendarBusyModule(Module):
    """Each person's calendars read every 15 minutes (CR18b): busy times hold Themi's own
    messages and count against the day's energy, and the agent sees what's on."""

    name = "calendar_busy"
    title = "Busy times"
    group = CALENDAR
    icon = icons.CALENDAR_BUSY
    summary = "Reads calendars every 15 minutes so Themi doesn't nudge people while they're busy."
    outside = Outside("Google, or whichever service a calendar is at")
    requires = ("calendars",)
    optional = ("calendar",)  # the events Themi made, checked after each read

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        reader = ctx.provide(
            CalendarReader(s.store, ctx.get(CalendarHub), ctx.get(Connections).lost)
        )
        events = ctx.maybe(keys.events)
        if events is not None:
            reader.listeners.append(events.settle_waiting)  # F37b
            reader.read_listeners.append(events.notice_gone)  # F109c
        s.calendar_source = reader.context
        s.outbox.calendar_blocks = reader.blocks
        ctx.get(EnergyModel).calendar_blocks = reader.blocks
        s.energy.add_condition("heavy_day_before", reader.heavy_day_before, "calendar")  # EM6
        ctx.periodic("calendar.busy", timedelta(minutes=15), reader.refresh)
