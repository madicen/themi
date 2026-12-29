"""IN5: the calendar hub and its reader as modules. The hub has no switch: it's on whenever a
calendar service (Google Calendar) is. The reader needs a service, never a certain one."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from themi import calendars
from themi.accounts.connections import Connections, Service
from themi.calendars import CalendarHub, CalendarReader, HouseholdCalendar
from themi.calendars.links import KIND, NAME, CalendarLinks
from themi.calendars.out import CalendarOut
from themi.channels.kinds import COMPANY, MessageKind
from themi.core import keys
from themi.energy import EnergyModel
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, Outside, icons
from themi.modules.groups import BEHIND_THE_SCENES, CALENDAR
from themi.public import Public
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
        }
    )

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


class CalendarBusyModule(Module):
    """Each person's calendars read every 15 minutes (CR18b): busy times hold Themi's own
    messages and count against the day's energy, and the agent sees what's on."""

    name = "calendar_busy"
    title = "Busy times"
    group = CALENDAR
    icon = icons.CALENDAR_BUSY
    summary = "Reads calendars every 15 minutes so Themi doesn't nudge people while they're busy."
    outside = Outside("Google, or the site a calendar's link is on")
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
