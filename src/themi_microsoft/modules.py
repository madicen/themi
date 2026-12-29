"""The Microsoft modules (IN11a): signing in, and what reads through it.

`microsoft` holds the household's app and everyone's sign-in, and does nothing by itself.
`outlook_mail` is a service of the mail hub, and `outlook_calendar` of the calendar hub. Each
module says which use it has (`wanted`), so signing in asks Microsoft for that and nothing more.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import partial

from themi.accounts.connections import Connections, Service
from themi.calendars import CalendarHub
from themi.channels.kinds import MessageKind
from themi.contacts import AccountContacts, Contacts
from themi.list_apps import ListApps
from themi.mail import MailHub
from themi.modules import (
    AccountNeed,
    Module,
    ModuleContext,
    ModuleSetup,
    Outside,
    Said,
    as_job,
    icons,
)
from themi.modules.groups import CALENDAR, SERVICES
from themi.voice_inbox import USE, VoiceInbox
from themi_microsoft import pages
from themi_microsoft.graph import Graph
from themi_microsoft.outlook_calendar import OutlookCalendarService
from themi_microsoft.outlook_contacts import OutlookContacts
from themi_microsoft.outlook_mail import LOST, OutlookMail
from themi_microsoft.secret_end import SecretEnd
from themi_microsoft.settings import MicrosoftSettings
from themi_microsoft.sign_in import PROVIDER, MicrosoftAccounts, MicrosoftConfig
from themi_microsoft.todo import ToDoInbox, ToDoLists

OUTLOOK = Service(  # on "Add an account"
    PROVIDER, "Outlook", "Outlook.com and Microsoft 365", 30,
    about=(
        "Microsoft will ask what Themi may use. Themi is your family's own server, set up by an "
        "admin, so Microsoft may say it doesn't know who made it.",
        "Themi never sees your password. You can take the access back there at any time.",
    ),
    start=pages.START, lost=LOST, company="Microsoft",
    after="Themi is still on Microsoft's list of apps you've allowed, until you take it off "
    "there: account.live.com/consent/Manage, or myapps.microsoft.com for a work account.",
    words={
        USE: "Takes each task you add to the Tasks list in Microsoft To Do as something you asked "
        "Themi for, then marks it completed there. What's there already stays.",
        "groceries": "Keeps a list called Groceries in Microsoft To Do in step with the grocery "
        "list, both ways. Themi makes it if you have none.",
    },
)  # fmt: skip


class MicrosoftModule(Module):
    """Signing in to Microsoft accounts, for the modules that read through them."""

    name = "microsoft"
    title = "Microsoft accounts"
    group = SERVICES
    icon = icons.KEY
    summary = "Lets each person sign in to their Microsoft account, for Outlook."
    outside = Outside("Microsoft")
    cost = "Free"
    kind = "connector"
    aliases = ("outlook", "hotmail", "office 365")
    website = "Each person signs in to their Microsoft account on Accounts (/accounts)."
    needs_accounts = AccountNeed(
        "a Microsoft account", "/accounts", "each person",
        f"SELECT 1 FROM linked_accounts WHERE provider = '{PROVIDER}' LIMIT 1",
    )  # fmt: skip
    settings = MicrosoftSettings

    def __init__(self, config: MicrosoftConfig, ends: date) -> None:
        self.config = config
        self.ends = ends

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        said = setup.read(MicrosoftSettings)
        config = said.config()
        return cls(config, said.ends) if config else None

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        accounts = ctx.provide(MicrosoftAccounts(s.store, self.config))
        ctx.provide(
            Graph(accounts)
        )  # one for both: Microsoft counts an account's requests together
        ctx.get(Connections).when_removed.append(lambda account: accounts.forget(account.id))
        ctx.web(pages.routes)
        end = SecretEnd(s.store, s.outbox, accounts, self.ends)
        ctx.periodic("microsoft.secret_end", timedelta(hours=6), end.check)
        ctx.periodic(
            "microsoft.forget_states", timedelta(days=1), as_job(accounts.sign_ins.forget_expired)
        )


class OutlookMailModule(Module):
    """Outlook's mail, read every minute, as a service of the mail hub."""

    name = "outlook_mail"
    title = "Outlook mail"
    group = SERVICES
    icon = icons.MAIL_OPEN
    summary = "Reads each signed-in Outlook inbox every minute, for the email features."
    outside = Outside("Microsoft")
    kind = "connector"
    aliases = ("hotmail", "microsoft 365")
    requires = ("microsoft", "mail")
    provides = "mail"

    def install(self, ctx: ModuleContext) -> None:
        hub, accounts = ctx.get(MailHub), ctx.get(MicrosoftAccounts)
        accounts.wanted.add("mail")
        ctx.get(Connections).offer(OUTLOOK, "mail")
        mail = OutlookMail(ctx.get(Graph))
        hub.register(mail)
        ctx.periodic("outlook.poll", timedelta(minutes=1), partial(hub.poll_all, mail.name))


class OutlookCalendarModule(Module):
    """IN12: Outlook's calendars, as a service of the calendar hub."""

    name = "outlook_calendar"
    title = "Outlook calendar"
    group = CALENDAR
    icon = icons.CALENDAR_PERSON
    summary = "Reads and writes the calendars of each signed-in Outlook account."
    outside = Outside("Microsoft")
    kind = "connector"
    aliases = ("microsoft 365",)
    requires = ("microsoft", "calendars")
    provides = "calendars"

    def install(self, ctx: ModuleContext) -> None:
        ctx.get(MicrosoftAccounts).wanted.add("calendar")
        ctx.get(Connections).offer(OUTLOOK, "calendar")
        ctx.get(CalendarHub).register(OutlookCalendarService(ctx.get(Graph)))


class OutlookContactsModule(Module):
    """IN13: Outlook's contacts, for the modules that look someone up."""

    name = "outlook_contacts"
    title = "Outlook contacts"
    group = SERVICES
    icon = icons.CONTACT_BOOK
    summary = "Looks someone up in the contacts of your own Outlook account."
    outside = Outside("Microsoft")
    kind = "connector"
    aliases = ("microsoft 365",)
    requires = ("microsoft", "contact_books")
    provides = "contact_books"

    def install(self, ctx: ModuleContext) -> None:
        connections = ctx.get(Connections)
        ctx.get(MicrosoftAccounts).wanted.add("contacts")
        connections.offer(OUTLOOK, "contacts")
        outlook = OutlookContacts(ctx.get(Graph))
        connections.when_removed.append(lambda account: outlook.forget(account.id))
        ctx.get(Contacts).register(
            AccountContacts(
                ctx.services.store, PROVIDER, "Outlook contacts", outlook.search, connections.lost
            )
        )


class MicrosoftToDoModule(Module):
    """IN18: Microsoft To Do's Tasks list, taken in."""

    name = "microsoft_todo"
    message_kinds = (MessageKind(ToDoInbox.kind, "capacity"),)
    title = "Microsoft To Do"
    group = SERVICES
    icon = icons.TICK_CIRCLE
    summary = "Tasks added to the Tasks list in Microsoft To Do come into Themi."
    outside = Outside("Microsoft")
    kind = "connector"
    aliases = ("outlook tasks", "microsoft 365")
    sample = (
        Said("You added the dentist in Microsoft To Do, so I'll remind you on Friday."),
        Said("great", me=True),
    )
    requires = ("microsoft",)

    def install(self, ctx: ModuleContext) -> None:
        def offer(use: str) -> None:
            ctx.get(MicrosoftAccounts).wanted.add(use)
            ctx.get(Connections).offer(OUTLOOK, use)

        offer(USE)
        hub, graph = ctx.get(VoiceInbox), ctx.get(Graph)
        hub.register(ToDoInbox(ctx.services.store, graph))
        ctx.get(ListApps).register(ToDoLists(graph, offer))
        ctx.periodic("microsoft_todo.inbox", timedelta(minutes=1), partial(hub.run, PROVIDER))
