"""CR2c: the Google modules. Each brings a connector with the features built on it.

- `google`: linking Google accounts (OAuth), which Gmail, Calendar, Tasks and the
  cookbook all go through.
- `gmail`: reading mail, for the mail hub. CR18b: triage, forwarding, urgent senders,
  expected emails and the noise digest are modules on top of that.
- `calendar`: calendars read and written, events, and tasks on the family calendar.
  CR18b: busy times, task blocks, twins and copies are modules on top of it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Any

from themi.accounts import Member
from themi.channels.kinds import COMPANY, TASK_MESSAGE, MessageKind
from themi.connectors.rates import FrankfurterClient, RateSource
from themi.core import groups
from themi.core.approvals import ApprovalsUI, NotEver
from themi.core.calendar_view import CalendarPreferences
from themi.energy import EnergyModel
from themi.mail import MailHub
from themi.migration import ownership as own
from themi.modules import (
    STAYS_HOME,
    AccountNeed,
    Module,
    ModuleContext,
    ModuleSetup,
    Outside,
    Said,
    as_job,
    icons,
)
from themi.modules.groups import SERVICES
from themi.modules.prompt import PromptFragment
from themi.modules.web import MenuEntry, WaitingLink
from themi.standard.currency import FRANKFURTER_METER, Converter
from themi.standard.tasks import TaskBoard
from themi.usage import Meter
from themi_google import email_forward, google_groups, parcel_reread, parcel_words
from themi_google.calendar import TaskCalendar
from themi_google.calendar_copies import CalendarCopies
from themi_google.calendar_moves import CATEGORY as MOVE_CATEGORY
from themi_google.calendar_moves import CalendarMoves
from themi_google.calendar_twins import CalendarTwins
from themi_google.connectors.gcal import CalendarSync
from themi_google.connectors.gcal.busy import CalendarBusy
from themi_google.connectors.gmail import GmailService
from themi_google.connectors.google import (
    CALENDAR_SCOPES,
    GMAIL_SCOPE,
    GoogleAccounts,
    GoogleConfig,
    GoogleOAuth,
    ScopeNeed,
)
from themi_google.deliveries import Deliveries
from themi_google.events import FROM_EMAIL, Events
from themi_google.expected import ExpectedEmails
from themi_google.google_settings import GoogleSettings
from themi_google.groups import CALENDAR, EMAIL
from themi_google.kinds import EMAIL_MESSAGE
from themi_google.noise_digest import NoiseDigest, NoisePreferences
from themi_google.parcel_follow_up import ParcelFollowUp
from themi_google.senders import SenderSuggestions
from themi_google.task_blocks import TaskBlocks
from themi_google.triage import EmailTriage
from themi_google.web.open_email import EmailLinkSettings


def needs_of(modules: list[Module]) -> list[ScopeNeed]:
    """CR18a: what the loaded modules need from a Google account, each declaring it as
    `google_scopes` (a tuple of ScopeNeed); a module without it needs nothing."""
    return [need for m in modules for need in getattr(m, "google_scopes", ())]


# UC3: Gmail, Calendar, Tasks, Docs and Sheets together. Google's quotas are per Cloud
# project and far above a household's use (Gmail's is a billion units a day), so no limit.
GOOGLE_METER = Meter("google.requests", "Google", "requests", group="Google", order=10)


class GoogleModule(Module):
    """Linking Google accounts, for the Google modules that read and write through them."""

    name = "google"
    title = "Google accounts"
    group = SERVICES
    icon = icons.ACCOUNTS
    summary = "Lets each person link their Google account, for Gmail, Calendar and the rest."
    outside = Outside("Google")
    cost = "Free"
    kind = "connector"
    website = "Each person links their Google account on Accounts (/accounts)."
    needs_accounts = AccountNeed(
        "a Google account", "/accounts", "each person", "SELECT 1 FROM linked_accounts LIMIT 1"
    )
    settings = GoogleSettings

    def __init__(self, config: GoogleConfig) -> None:
        self.config = config

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        google = setup.read(GoogleSettings).config()
        return cls(google) if google else None

    def install(self, ctx: ModuleContext) -> None:
        store = ctx.services.store
        google = GoogleAccounts(store, GoogleOAuth(store.db, store.cipher, self.config))
        google.wants = lambda: needs_of(ctx.modules)  # CR18a: asked when linking
        google.tally = ctx.usage_meter(GOOGLE_METER)  # UC3
        ctx.provide(google)
        from themi_google.web import google_pages

        ctx.web(google_pages.routes)  # sign in with Google, and linking accounts
        ctx.accounts_section(  # CR17a: first on Accounts
            "accounts/google.html",
            10,
            values=google_pages.section_values(ctx.services),
            problems=google_pages.broken_accounts(ctx.services),
        )
        ctx.periodic(
            "google.forget_states", timedelta(days=1), as_job(google.oauth.forget_expired_states)
        )


class GmailModule(Module):
    """Gmail: mail read every minute, as a service of the mail hub (IN3a). CR18b: what follows
    from the mail (triage, forwarding, urgent senders, expected emails, the noise digest) is in
    modules of its own, which require the hub."""

    name = "gmail"
    message_kinds = (EMAIL_MESSAGE,)
    title = "Gmail"
    group = EMAIL
    icon = icons.MAIL
    summary = "Reads each linked Gmail account every minute, for the email features."
    outside = Outside("Google")
    kind = "connector"
    google_scopes = (ScopeNeed("Gmail", (GMAIL_SCOPE,)),)
    requires = ("google", "mail")
    provides = "mail"

    def install(self, ctx: ModuleContext) -> None:
        hub, gmail = ctx.get(MailHub), GmailService(ctx.get(GoogleAccounts))
        hub.register(gmail)
        ctx.periodic("gmail.poll", timedelta(minutes=1), partial(hub.poll_all, gmail.name))


class EmailTriageModule(Module):
    """New mail sorted: what needs them now, what can wait, what's noise (CR18b)."""

    name = "email_triage"
    message_kinds = (EMAIL_MESSAGE, MessageKind("other", "receptivity", private=True))
    title = "Email triage"
    group = EMAIL
    icon = icons.FUNNEL
    actions = ("email_mark_read", "email_archive_noise", "email_reply", "email_keep")
    own_screen_only = ("email_mark_read", "email_archive_noise", "email_reply", "email_keep")  # CH4
    summary = "Sorts new mail into what needs someone now, what can wait, and what's noise."
    outside = Outside("Google")
    sample = (
        Said(
            "An email that looks time-sensitive arrived from the school office: early "
            "pickup on Friday, at 12:30."
        ),
        Said("make it a task", me=True),
        Said('Added "Early pickup", due Friday.'),
    )
    tool_groups = (google_groups.EMAIL,)
    requires = ("mail",)
    optional = ("google",)  # an account just linked is asked about
    household = EmailLinkSettings  # F58a: how [Open in Gmail] opens the iPhone's Gmail app

    def install(self, ctx: ModuleContext) -> None:
        triage = ctx.provide(EmailTriage(ctx.services, ctx.get(MailHub)))
        triage.install()
        ctx.services.energy.add_load_source("replies", triage.reply_loads, "work")  # EM5
        deliveries = ctx.provide(Deliveries(ctx.services))  # WL8: parcels, for the wall
        triage.verdict_listeners.append(deliveries.on_verdict)
        ctx.provide(ParcelFollowUp(ctx.services, deliveries)).install()  # PD5: Not there
        ctx.services.tools.register(parcel_words.parcel_status)  # PT6a: "where's my order?"
        from themi_google.web import open_email

        ctx.web(open_email.routes)  # F56a: [Open in Gmail] opens the app on a phone
        ctx.periodic("email.triage", timedelta(minutes=1), triage.run)
        # PD1: the last month's mail read again for numbers the finder now knows
        ctx.periodic(
            "parcels.reread", parcel_reread.EVERY, partial(parcel_reread.reread, triage, deliveries)
        )


class EmailForwardingModule(Module):
    """F31d: forwarding an email to someone, from chat (CR18b)."""

    name = "email_forwarding"
    title = "Forwarding email"
    group = EMAIL
    icon = icons.MOVE
    actions = ("email_forward",)
    own_screen_only = ("email_forward",)  # CH4
    summary = "Forwards an email to someone, when asked in chat."
    outside = Outside("Google")
    sample = (
        Said("send the recital email to Sam", me=True),
        Said('Forwarding to Sam: "Spring recital times" from the music school. Shall I send it?'),
        Said("yes", me=True),
    )
    tool_groups = (google_groups.EMAIL,)
    requires = ("mail",)

    def install(self, ctx: ModuleContext) -> None:
        email_forward.install(ctx.services)


class UrgentSendersModule(Module):
    """Senders who always count as time-sensitive, and suggestions of new ones (CR18b)."""

    name = "urgent_senders"
    title = "Urgent senders"
    group = EMAIL
    icon = icons.BELL
    summary = "Senders whose mail always counts as time-sensitive."
    outside = STAYS_HOME
    sample = (
        Said("mail from the school is always urgent", me=True),
        Said("Added: mail from the school always counts as time-sensitive now."),
    )
    tool_groups = (google_groups.EMAIL,)
    requires = ("mail",)

    def install(self, ctx: ModuleContext) -> None:
        senders = ctx.provide(SenderSuggestions(ctx.services))
        senders.install()
        ctx.periodic("email.senders", timedelta(hours=6), senders.offer)


class ExpectedEmailsModule(Module):
    """Recurring mail that should arrive, and a word when it doesn't (CR18b). It sees mail
    through triage."""

    name = "expected_emails"
    message_kinds = (EMAIL_MESSAGE,)
    title = "Expected emails"
    group = EMAIL
    icon = icons.CLOCK
    actions = ("email_mark_read",)
    own_screen_only = ("email_mark_read",)  # CH4
    summary = "Watches for mail that should arrive, like a bill, and says when it doesn't."
    outside = Outside("Google, and frankfurter.dev for exchange rates")
    sample = (
        Said("tell me if the water bill doesn't come", me=True),
        Said("I'll watch for it each month."),
        Said(
            "The water bill hasn't shown up yet. It usually comes every month; the last "
            "one arrived October 3."
        ),
    )
    tool_groups = (google_groups.EMAIL,)
    requires = ("mail", "email_triage")

    def __init__(self, rates: RateSource | None = None) -> None:
        self.rates = rates  # F50b: Frankfurter's, unless tests hand in a fake

    def install(self, ctx: ModuleContext) -> None:
        source = self.rates or FrankfurterClient()
        if isinstance(source, FrankfurterClient):
            source.tally = ctx.usage_meter(FRANKFURTER_METER)  # UC3
        ctx.provide(Converter(ctx.services.store.db, source))
        expected = ctx.provide(ExpectedEmails(ctx.services, ctx.get(MailHub)))
        expected.install()
        ctx.periodic("email.expected", timedelta(hours=1), expected.check_overdue)
        ctx.periodic("email.amounts_recheck", timedelta(hours=1), expected.recheck_amounts)


class NoiseDigestModule(Module):
    """F16b: emails that look like noise, offered for archiving all together (CR18b). Triage
    finds them."""

    name = "noise_digest"
    message_kinds = (EMAIL_MESSAGE,)
    title = "Noise digest"
    group = EMAIL
    icon = icons.LISTS
    actions = ("email_archive_noise", "email_archive_sender")  # WS19: Always archive from
    own_screen_only = ("email_archive_noise", "email_archive_sender")  # CH4
    summary = "Gathers emails that look like noise and offers to archive them together."
    outside = Outside("Google")
    sample = (
        Said("6 emails look like noise. Archive them all?"),
        Said("yes, but keep the garden one", me=True),
        Said("Archived 5. The garden one is still in your inbox."),
    )
    preferences = NoisePreferences  # kept under "gmail", where they always were
    tool_groups = (google_groups.EMAIL,)
    requires = ("mail", "email_triage")
    migrations = Path(__file__).parent / "noise_schema"  # WS19: Always archive from
    ownership = own.tables({"noise_senders": own.member()})

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        noise = ctx.provide(NoiseDigest(s, ctx.get(ApprovalsUI), ctx.get(MailHub)))
        noise.install()
        ctx.waiting_link(noise_link(noise))  # CR17a: one link on the dashboard, not a card each
        from themi_google.web import email_pages

        ctx.web(  # the noise digest's page
            email_pages.routes,
            MenuEntry(
                "/email/noise",
                "Emails to archive",
                "Noise to clear out of your inbox",
                50,
                icons.MAIL,
            ),
        )
        ctx.periodic("email.noise", timedelta(minutes=5), noise.run)


def noise_link(noise: NoiseDigest) -> Callable[[Member], WaitingLink | None]:
    """F16b: the emails that look like noise, as one line in "Waiting on you"."""

    def link(member: Member) -> WaitingLink | None:
        waiting = noise.waiting(member)
        if not waiting:
            return None
        n = len(waiting)
        return WaitingLink(
            "/email/noise",
            f"{n} email{'' if n == 1 else 's'} that look like noise, to archive or keep",
            frozenset(a.id for a in waiting),
        )

    return link


# CR8a: the system prompt's rules about this module's feature.
CALENDAR_PROMPT_RULES = (
    PromptFragment(
        "calendar.an-appointment-or-event",
        "act",
        120,
        """\
- An appointment or event at a set time ("the dentist Tuesday at 3") goes on a calendar
  (add_calendar_event, theirs or the family's); something they have to do is a task.""",
    ),
)


class CalendarModule(Module):
    """Google Calendar: each person's calendars, events made from chat, and tasks with
    dates on the family calendar. CR18b: busy times, task blocks, twins and copies are in
    modules of their own that require this one."""

    name = "calendar"
    message_kinds = (MessageKind("calendar", "receptivity"),)
    title = "Google Calendar"
    group = CALENDAR
    icon = icons.WEEK
    actions = ("calendar_write", "calendar_event", "calendar_event_change", "calendar_from_email")
    on_shared_screens = ("calendar_write", "calendar_event", "calendar_event_change")  # CH4
    own_screen_only = ("calendar_from_email",)  # CH4
    summary = "Each person's calendars, events made from chat, and one for everyone."
    outside = Outside("Google")
    sample = (
        Said("put piano on Thursdays at 4", me=True),
        Said("Piano, Thursdays at 4 pm, on your calendar. Is that right?"),
        Said("yes", me=True),
        Said("Piano is on your calendar."),
    )
    kind = "connector"
    google_scopes = (ScopeNeed("the calendar", CALENDAR_SCOPES),)
    tool_groups = (groups.CALENDAR,)
    preferences = CalendarPreferences
    requires = ("google", "tasks")
    optional = ("email_triage",)  # events made from emails

    def install(self, ctx: ModuleContext) -> None:
        ctx.prompt(*CALENDAR_PROMPT_RULES)
        s = ctx.services
        from themi_google.web import google_pages

        ctx.accounts_section(  # CR17a: the family calendar, under Household connections
            "accounts/family_calendar.html",
            60,
            values=google_pages.calendar_values(s),
            routes=google_pages.calendar_routes,
            household=True,
            problems=google_pages.calendar_problem(s),
        )
        sync = CalendarSync(s.store, ctx.get(GoogleAccounts))
        ctx.provide(sync)
        ctx.provide(TaskCalendar(s, ctx.get(TaskBoard), sync, ctx.scheduler)).install()
        events = ctx.provide(Events(s))
        events.install()
        # F37c: [Not ever] on an email's calendar card, and the senders they skip
        ctx.get(ApprovalsUI).not_ever[FROM_EMAIL] = NotEver(
            "calendar offers", events.sender_of, events.skip_sender
        )

        def skipped_senders(member: Member) -> dict[str, object]:
            return {"skipped_senders": events.skips(member)}

        def save_skips(member: Member, form: Any) -> None:
            for row in events.skips(member):
                if form.get(f"unskip_{row['category']}_{row['address']}"):
                    events.unskip(member, row["address"], row["category"])

        ctx.settings_section(
            "settings/skipped_senders.html", values=skipped_senders, save=save_skips
        )


class CalendarBusyModule(Module):
    """Each person's calendars read every 15 minutes (CR18b): busy times hold Themi's own
    messages and count against the day's energy, and the agent sees what's on."""

    name = "calendar_busy"
    title = "Busy times"
    group = CALENDAR
    icon = icons.CALENDAR_BUSY
    summary = "Reads calendars every 15 minutes so Themi doesn't nudge people while they're busy."
    outside = Outside("Google")
    requires = ("calendar",)

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        busy = CalendarBusy(s.store, ctx.get(CalendarSync))
        ctx.provide(busy)
        busy.listeners.append(ctx.get(Events).settle_waiting)  # F37b
        busy.read_listeners.append(ctx.get(Events).notice_gone)  # F109c
        s.calendar_source = busy.context
        s.outbox.calendar_blocks = busy.blocks
        ctx.get(EnergyModel).calendar_blocks = busy.blocks
        s.energy.add_condition("heavy_day_before", busy.heavy_day_before, "calendar")  # EM6
        ctx.periodic("calendar.busy", timedelta(minutes=15), busy.refresh)


class CalendarTwinsModule(Module):
    """F34e: the same event on two calendars, asked about once (CR18b)."""

    name = "calendar_twins"
    message_kinds = (MessageKind("calendar_twin", "receptivity", held_by=(*COMPANY, "burnout")),)
    title = "Duplicate events"
    group = CALENDAR
    icon = icons.MOVE
    actions = ("calendar_twins",)
    on_shared_screens = ("calendar_twins",)  # CH4
    summary = "Notices the same event on two calendars and asks about it once."
    outside = STAYS_HOME
    sample = (
        Said(
            'These look like the same thing, on Friday: "Book club" and "Book club at '
            'ours". Merge them into one?'
        ),
        Said("yes", me=True),
        Said("Movie night is one event now. Undo is here for a day."),
    )
    requires = ("calendar", "calendar_busy")

    def install(self, ctx: ModuleContext) -> None:
        ctx.provide(CalendarTwins(ctx.services, ctx.get(Events))).install()


class CalendarCopiesModule(Module):
    """F34f: a calendar shown on the family calendar, as much of it as they choose (CR18b)."""

    name = "calendar_copies"
    title = "Calendar copies"
    group = CALENDAR
    icon = icons.COPIES
    summary = "Shows a calendar on the family calendar, with as much detail as its owner chooses."
    outside = Outside("Google")
    requires = ("calendar", "calendar_busy")

    def install(self, ctx: ModuleContext) -> None:
        ctx.provide(CalendarCopies(ctx.services)).install()


class CalendarMovesModule(Module):
    """MV1: an event moved to another calendar from its card on the wall (the Move Events
    Plan): every calendar Themi can write to, with Undo."""

    name = "calendar_moves"
    title = "Move events"
    group = CALENDAR
    icon = icons.CALENDAR_MOVE
    actions = (MOVE_CATEGORY,)
    on_shared_screens = (MOVE_CATEGORY,)  # CH4
    summary = "Moves an event to another calendar from its card on the wall, with Undo."
    outside = Outside("Google")
    requires = ("calendar", "calendar_busy")
    migrations = Path(__file__).parent / "calendar_moves_schema"
    ownership = own.tables({"calendar_moves": own.HOUSEHOLD})  # MG1

    def install(self, ctx: ModuleContext) -> None:
        ctx.provide(CalendarMoves(ctx.services, ctx.scheduler)).install()


class TaskBlocksModule(Module):
    """Time held on the calendar for a task (CR18b)."""

    name = "task_blocks"
    message_kinds = (TASK_MESSAGE,)
    title = "Time for tasks"
    group = CALENDAR
    icon = icons.CLOCK
    summary = "Holds time on the calendar for a task."
    outside = Outside("Google")
    sample = (
        Said("make time Saturday for the bathroom", me=True),
        Said("Time for the bathroom: Saturday from 10 to 11 am, on your calendar. Is that right?"),
        Said("yes", me=True),
    )
    requires = ("calendar",)
    optional = ("calendar_busy",)  # windows outside busy times, when it's there

    def install(self, ctx: ModuleContext) -> None:
        blocks = ctx.provide(TaskBlocks(ctx.services, ctx.get(TaskBoard)))
        blocks.install()
        ctx.periodic("blocks.tick", timedelta(minutes=5), blocks.tick)
