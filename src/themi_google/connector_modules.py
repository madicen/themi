"""CR2c: the modules that come with one outside service each.

Each takes its connector's client or config in its constructor, and is in the module
list only when that service is set up. What the module's feature does lives in its own
file; this one only wires the connector to it.
"""

from __future__ import annotations

from datetime import timedelta

from themi.channels.kinds import COMPANY, TASK_MESSAGE, TRAVEL_MESSAGE, MessageKind
from themi.connectors.travel import TravelClient
from themi.core import groups
from themi.modules import Module, ModuleContext, ModuleSetup, Outside, Said, icons
from themi.modules.prompt import PromptFragment
from themi.standard.tasks import TaskBoard
from themi.usage import Limits, Meter
from themi.voice_inbox import VoiceInbox
from themi_google import google_groups
from themi_google.connectors.google import TASKS_SCOPE, GoogleAccounts, ScopeNeed
from themi_google.email_audit import EmailAudit
from themi_google.google_settings import GoogleSettings, TravelSettings
from themi_google.google_tasks import GoogleTasksInbox
from themi_google.google_tasks_list import GoogleTaskList
from themi_google.groups import CALENDAR, EMAIL
from themi_google.route_stops import RouteStopSettings
from themi_google.travel import ASK_EVERY, JOB_EVERY, TravelHeadsUps, TravelPreferences


class EmailAuditModule(Module):
    """E2: the email audit, over Gmail."""

    name = "email_audit"
    message_kinds = (
        MessageKind("email_audit", "receptivity", held_by=("burnout",), private=True),
        TASK_MESSAGE,
    )
    title = "Email audit"
    group = EMAIL
    icon = icons.MAGNIFIER
    summary = "Goes through an inbox with someone, sender by sender, to decide what matters."
    outside = Outside("Google")
    sample = (
        Said("Email audit: 3 to look at, one at a time. Start now, or later?"),
        Said("now", me=True),
        Said("1 of 3. Mail from the school office. How soon does it need you?"),
    )
    tool_groups = (google_groups.EMAIL,)
    requires = ("tasks", "mail")

    def install(self, ctx: ModuleContext) -> None:
        ctx.provide(EmailAudit(ctx.services, ctx.get(TaskBoard))).install()


class GoogleTasksModule(Module):
    """GT1: a Google Tasks list as an inbox, and Themi's tasks kept in step with it."""

    name = "google_tasks"
    message_kinds = (MessageKind("google_task", "capacity"),)
    title = "Google Tasks"
    group = CALENDAR
    icon = icons.TICK_BOX
    summary = "Tasks added to Google Tasks, like by voice on a speaker, come into Themi."
    outside = Outside("Google")
    kind = "connector"
    requires = ("google", "tasks")
    google_scopes = (
        ScopeNeed(
            "Google Tasks",
            (TASKS_SCOPE,),
            "Google Tasks isn't allowed for this account yet. Linking it again lets Themi take "
            "what you add to Google Tasks by voice.",
        ),
    )

    def __init__(self, tasks_url: str) -> None:
        self.tasks_url = tasks_url

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        google = setup.read(GoogleSettings, "google").config()
        return cls(google.tasks_url) if google else None

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        hub = ctx.get(VoiceInbox)
        inbox = ctx.provide(
            GoogleTasksInbox(
                s, ctx.get(GoogleAccounts), self.tasks_url, hub,
                GoogleTaskList(s, ctx.get(TaskBoard)),  # GT1b
            )
        )  # fmt: skip
        hub.register(inbox)
        ctx.periodic("google_tasks.inbox", timedelta(minutes=1), inbox.run)


# CR8a: the system prompt's rules about this module's feature.
TRAVEL_PROMPT_RULES = (
    PromptFragment(
        "travel.for-an-event-with",
        "act",
        140,
        """\
- For an event with an address, a heads-up to get ready goes out at the leave time minus that
  person's "getting ready" minutes (My settings), to whoever's calendar it's on; drive_time
  says when. Never say there are no advance reminders. Extra reminders they ask for ("remind
  me at 2 and 3 about tutoring") are add_reminder, one each: a message, not a task.""",
    ),
)


# UC3: TomTom's free plan, 2,500 non-tile requests a day (developer.tomtom.com/pricing, as
# guides quote it; one 2026 report says it is now monthly).
TOMTOM_METER = Meter(
    "tomtom.requests", "TomTom", "requests", group="Web", order=20,
    limits=Limits(per_day=2500, resets="UTC", source="developer.tomtom.com/pricing",
                  checked="2026-11"),
)  # fmt: skip


class TravelModule(Module):
    """K4: travel times, and "time to get ready"."""

    name = "travel"
    message_kinds = (
        TRAVEL_MESSAGE,
        MessageKind("travel_map", "receptivity", timing="at_once"),
        MessageKind("parking_question", "receptivity", held_by=(*COMPANY, "burnout")),
    )
    title = "Travel times"
    group = CALENDAR
    icon = icons.CAR
    summary = "Works out travel time to events and says when it's time to get ready."
    outside = Outside("TomTom and OpenStreetMap")
    sample = (
        Said("Dentist at 3 pm, about 35 min with traffic: leave around 2:20 pm."),
        Said("we need to get gas on the way", me=True),
        Said("Added a stop for gas on the way, so leaving around 2:10 pm works."),
    )
    cost = "Free plan is enough"
    kind = "connector"
    tool_groups = (groups.CALENDAR,)
    preferences = TravelPreferences
    settings = TravelSettings
    household = RouteStopSettings  # RS3: the family's gas stops

    def __init__(self, client: TravelClient) -> None:
        self.client = client

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        return cls(TravelClient(setup.read(TravelSettings).tomtom_api_key))

    async def check(self) -> str | None:
        try:
            found = await self.client.geocode("Pike Place Market, Seattle")
        except Exception as exc:  # whatever went wrong, said once, for Test
            return f"The map service didn't answer: {exc}"
        return None if found is not None else "The map service found nothing for a test address."

    def install(self, ctx: ModuleContext) -> None:
        ctx.prompt(*TRAVEL_PROMPT_RULES)
        self.client.tally = ctx.usage_meter(TOMTOM_METER)  # UC3
        heads_ups = ctx.provide(TravelHeadsUps(ctx.services, self.client))
        heads_ups.install()
        ctx.services.energy.add_load_source("travel", heads_ups.loads, "calendar")  # EM5
        ctx.periodic("travel.heads_up", JOB_EVERY, heads_ups.heads_up)
        ctx.periodic("travel.ask_parking", ASK_EVERY, heads_ups.ask_parking)  # PW2
