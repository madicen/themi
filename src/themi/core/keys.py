"""Keys for what features provide, for looking one up without importing it (CR3).

    services.maybe(keys.taskboard)  # TaskBoard | None

Each key names a class; the object is filed under that class's name. The names match
what the services hub held before CR3 (`services.taskboard`), so old code reads the same.

AR5a: the core's file has the standard modules' keys, and the few of a pack's the core asks
for. Each pack has its own, with the rest of its keys and everything here: code in the home
pack says `from themi_home import keys`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from themi.modules.registry import Key

if TYPE_CHECKING:
    from themi.accounts.connections import Connections
    from themi.accounts.moving import AccountMoves
    from themi.calendars.carry import CalendarCarry
    from themi.calendars.household import HouseholdCalendar
    from themi.calendars.hub import CalendarHub
    from themi.calendars.links import CalendarLinks
    from themi.calendars.out import CalendarOut
    from themi.calendars.reader import CalendarReader
    from themi.contacts import Contacts
    from themi.mail import MailHub
    from themi.migration.family_link import FamilyLinks
    from themi.migration.moves import Moves
    from themi.migration.pairing import Pairing
    from themi.standard.breaks import Breaks
    from themi.standard.burnout import Burnout
    from themi.standard.business_hours import BusinessHours
    from themi.standard.conversation_mode import ConversationMode
    from themi.standard.currency import Converter
    from themi.standard.day_summary import DaySummary
    from themi.standard.drawings import Drawings
    from themi.standard.feedback import FeedbackChat
    from themi.standard.focus import Focus
    from themi.standard.follow_ups import FollowUps
    from themi.standard.guides import Guides
    from themi.standard.habits import HabitReserve
    from themi.standard.item_emoji import ItemEmoji
    from themi.standard.journal import Journal
    from themi.standard.lists import Lists
    from themi.standard.memory import Memory
    from themi.standard.morning import MorningMessage
    from themi.standard.reactions import Reactions
    from themi.standard.routines import Routines
    from themi.standard.taking import Taking
    from themi.standard.talks import Talks
    from themi.standard.task_parts import TaskParts
    from themi.standard.tasks import TaskBoard
    from themi.standard.weather import Weather
    from themi.standard.web_search import WebSearch
    from themi_google.connectors.google import GoogleAccounts
    from themi_google.deliveries import Deliveries
    from themi_google.email_audit import EmailAudit
    from themi_google.events import Events
    from themi_google.travel import TravelHeadsUps
    from themi_home.body_double import BodyDouble
    from themi_home.buying import ThingsToBuy
    from themi_home.children import Children
    from themi_home.chore_chart import ChartQueue
    from themi_home.connectors.homeconnect import HomeConnectAccount
    from themi_home.groceries import GroceryList
    from themi_home.leftovers import Leftovers
    from themi_home.music import Music
    from themi_home.trips import Trips

memory: Key[Memory] = Key("Memory")
taskboard: Key[TaskBoard] = Key("TaskBoard")
task_parts: Key[TaskParts] = Key("TaskParts")  # F26c
habits: Key[HabitReserve] = Key("HabitReserve")
day_summary: Key[DaySummary] = Key("DaySummary")
morning: Key[MorningMessage] = Key("MorningMessage")
currency: Key[Converter] = Key("Converter")  # F50b: foreign amounts in dollars
feedback: Key[FeedbackChat] = Key("FeedbackChat")
lists: Key[Lists] = Key("Lists")
breaks: Key[Breaks] = Key("Breaks")
burnout: Key[Burnout] = Key("Burnout")
web_search: Key[WebSearch] = Key("WebSearch")
mail: Key[MailHub] = Key("MailHub")  # IN3a: mail, whichever service it's at
weather: Key[Weather] = Key("Weather")  # WX1
drawings: Key[Drawings] = Key("Drawings")  # DC1
business_hours: Key[BusinessHours] = Key("BusinessHours")
guides: Key[Guides] = Key("Guides")
taking: Key[Taking] = Key("Taking")
conversation: Key[ConversationMode] = Key("ConversationMode")
focus: Key[Focus] = Key("Focus")
follow_ups: Key[FollowUps] = Key("FollowUps")
reactions: Key[Reactions] = Key("Reactions")
journal: Key[Journal] = Key("Journal")
item_emoji: Key[ItemEmoji] = Key("ItemEmoji")  # F98
talks: Key[Talks] = Key("Talks")  # CV5
routines: Key[Routines] = Key("Routines")
pairing: Key[Pairing] = Key("Pairing")  # MG2: paired Themis, for moving an account
moves: Key[Moves] = Key("Moves")  # MG3: a member's move to another Themi
family_links: Key[FamilyLinks] = Key("FamilyLinks")  # MG6: a family link after a move

# What the core and the standard modules ask a pack for, when it's there. Better that the
# pack adds it through `ctx` (as it does a dashboard panel): this list should only shrink.
google: Key[GoogleAccounts] = Key("GoogleAccounts")
calendars: Key[CalendarReader] = Key("CalendarReader")  # what's on them, as last read
calendar_links: Key[CalendarLinks] = Key("CalendarLinks")  # IN10a
calendar_out: Key[CalendarOut] = Key("CalendarOut")  # IN10b
household_calendar: Key[HouseholdCalendar] = Key("HouseholdCalendar")  # 26
account_moves: Key[AccountMoves] = Key("AccountMoves")  # IN14: to another account of theirs
connections: Key[Connections] = Key("Connections")  # IN7: accounts to add, and their health
calendar_carry: Key[CalendarCarry] = Key("CalendarCarry")  # IN15: to another account
calendar_hub: Key[CalendarHub] = Key("CalendarHub")  # IN5: whichever service they're at
events: Key[Events] = Key("Events")
travel: Key[TravelHeadsUps] = Key("TravelHeadsUps")
email_audit: Key[EmailAudit] = Key("EmailAudit")
deliveries: Key[Deliveries] = Key("Deliveries")  # WL8: parcels from shipping emails
groceries: Key[GroceryList] = Key("GroceryList")
leftovers: Key[Leftovers] = Key("Leftovers")  # FR1: food in the fridges to get to
trips: Key[Trips] = Key("Trips")  # VA1: trips away, and vacation mode
children: Key[Children] = Key("Children")  # KM3: guardians, stages and grants
chart_queue: Key[ChartQueue] = Key("ChartQueue")
buying: Key[ThingsToBuy] = Key("ThingsToBuy")
body_double: Key[BodyDouble] = Key("BodyDouble")
music: Key[Music] = Key("Music")
home_connect: Key[HomeConnectAccount] = Key("HomeConnectAccount")
contacts: Key[Contacts] = Key("Contacts")  # F66g, IN13: every source
