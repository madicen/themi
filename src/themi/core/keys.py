"""Keys for what features provide, for looking one up without importing it (CR3).

    services.maybe(keys.triage)  # EmailTriage | None

Each key names a class; the object is filed under that class's name. The names match
what the services hub held before CR3 (`services.triage`), so old code reads the same.
A key here is feature code, never core: CR10 splits this file by pack.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from themi.modules.registry import Key

if TYPE_CHECKING:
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
    from themi.standard.journal import Journal
    from themi.standard.lists import Lists
    from themi.standard.memory import Memory
    from themi.standard.reactions import Reactions
    from themi.standard.routines import Routines
    from themi.standard.taking import Taking
    from themi.standard.talks import Talks
    from themi.standard.task_parts import TaskParts
    from themi.standard.tasks import TaskBoard
    from themi.standard.weather import Weather
    from themi.standard.web_search import WebSearch
    from themi_cozyla.cozyla_routines import CozylaRoutines
    from themi_cozyla.cozyla_todos import CozylaTodos
    from themi_google.calendar_copies import CalendarCopies
    from themi_google.connectors.gcal import CalendarSync
    from themi_google.connectors.gcal.busy import CalendarBusy
    from themi_google.connectors.gmail import GmailSync
    from themi_google.connectors.google import GoogleAccounts
    from themi_google.contacts import Contacts
    from themi_google.deliveries import Deliveries
    from themi_google.email_audit import EmailAudit
    from themi_google.events import Events
    from themi_google.expected import ExpectedEmails
    from themi_google.google_tasks import GoogleTasksInbox
    from themi_google.noise_digest import NoiseDigest
    from themi_google.senders import SenderSuggestions
    from themi_google.task_blocks import TaskBlocks
    from themi_google.travel import TravelHeadsUps
    from themi_google.triage import EmailTriage
    from themi_home.appliances import Appliances
    from themi_home.baby import BabyLogs
    from themi_home.baby_doses import ChildMedicines
    from themi_home.baby_nights import BabyShifts
    from themi_home.baby_sitter import SitterLinks
    from themi_home.baby_visits import BabyVisits
    from themi_home.baby_wall import BabyWall
    from themi_home.body_double import BodyDouble
    from themi_home.buying import ThingsToBuy
    from themi_home.calls import VendorCalls
    from themi_home.children import Children
    from themi_home.chore_chart import ChartQueue
    from themi_home.connectors.catgenie import CatGenieWatcher
    from themi_home.connectors.homeconnect import HomeConnectAccount
    from themi_home.connectors.roborock import RoborockWatcher
    from themi_home.connectors.smarthq import OvenWatcher
    from themi_home.connectors.thinq import ThinqWatcher
    from themi_home.connectors.tuya import TuyaWatcher
    from themi_home.cookbook_save import CookbookSave
    from themi_home.cooking import Cooking
    from themi_home.dishwasher import Dishwasher
    from themi_home.expense_asks import ExpenseAsks
    from themi_home.expense_fill import ExpenseFill
    from themi_home.expense_sheets import ExpenseSheets
    from themi_home.expense_sync import ExpenseSync
    from themi_home.expenses import Expenses
    from themi_home.feeders import Feeders
    from themi_home.fridge_device import FridgeDevice
    from themi_home.groceries import GroceryList
    from themi_home.laundry import Laundry
    from themi_home.leftovers import Leftovers
    from themi_home.liaison import Liaison
    from themi_home.litter_box import LitterBox
    from themi_home.little import HelpLibrary
    from themi_home.little_cues import Cues
    from themi_home.little_daycare import Daycare
    from themi_home.little_kid_steps import KidSteps
    from themi_home.little_routines import PictureRoutines
    from themi_home.little_stories import CalmStories
    from themi_home.little_together import TogetherTiles
    from themi_home.maintenance import Maintenance
    from themi_home.meals import Meals
    from themi_home.milestones import Milestones
    from themi_home.milestones_story import Story
    from themi_home.milestones_visit import BeforeVisit
    from themi_home.music import Music
    from themi_home.oven import OvenControl
    from themi_home.pantry import Pantry
    from themi_home.recipe_groceries import RecipeGroceries
    from themi_home.recipe_ideas import RecipeIdeas
    from themi_home.recipes import Recipes
    from themi_home.safeway import SafewayCart
    from themi_home.safeway_orders import SafewayOrders
    from themi_home.school import SchoolJobs
    from themi_home.spending import Spending
    from themi_home.takeout import Takeout
    from themi_home.trip_ready import TripReady
    from themi_home.trips import Trips
    from themi_home.tween import TweenPrivacy
    from themi_home.vacuum import Vacuum
    from themi_home.web_recipes import WebRecipes
    from themi_home.which_list import WhichList

memory: Key[Memory] = Key("Memory")
taskboard: Key[TaskBoard] = Key("TaskBoard")
task_parts: Key[TaskParts] = Key("TaskParts")  # F26c
habits: Key[HabitReserve] = Key("HabitReserve")
google: Key[GoogleAccounts] = Key("GoogleAccounts")
gmail: Key[GmailSync] = Key("GmailSync")
calendar: Key[CalendarSync] = Key("CalendarSync")
calendars: Key[CalendarBusy] = Key("CalendarBusy")
calendar_copies: Key[CalendarCopies] = Key("CalendarCopies")
day_summary: Key[DaySummary] = Key("DaySummary")
events: Key[Events] = Key("Events")
travel: Key[TravelHeadsUps] = Key("TravelHeadsUps")
task_blocks: Key[TaskBlocks] = Key("TaskBlocks")
wall_routines: Key[CozylaRoutines] = Key("CozylaRoutines")
senders: Key[SenderSuggestions] = Key("SenderSuggestions")
email_audit: Key[EmailAudit] = Key("EmailAudit")
triage: Key[EmailTriage] = Key("EmailTriage")
deliveries: Key[Deliveries] = Key("Deliveries")  # WL8: parcels from shipping emails
noise: Key[NoiseDigest] = Key("NoiseDigest")
expected: Key[ExpectedEmails] = Key("ExpectedEmails")
currency: Key[Converter] = Key("Converter")  # F50b: foreign amounts in dollars
feedback: Key[FeedbackChat] = Key("FeedbackChat")
groceries: Key[GroceryList] = Key("GroceryList")
pantry: Key[Pantry] = Key("Pantry")
meals: Key[Meals] = Key("Meals")
leftovers: Key[Leftovers] = Key("Leftovers")  # FR1: food in the fridges to get to
trips: Key[Trips] = Key("Trips")  # VA1: trips away, and vacation mode
children: Key[Children] = Key("Children")  # KM3: guardians, stages and grants
baby_logs: Key[BabyLogs] = Key("BabyLogs")  # KB1: the baby's logs
baby_shifts: Key[BabyShifts] = Key("BabyShifts")  # KB3: night shifts
child_medicines: Key[ChildMedicines] = Key("ChildMedicines")  # KB5: her medicines
baby_visits: Key[BabyVisits] = Key("BabyVisits")  # KB6: checkups and their questions
baby_wall: Key[BabyWall] = Key("BabyWall")  # KB7: the baby card on the wall
sitter_links: Key[SitterLinks] = Key("SitterLinks")  # KB9: the sitter card's links
milestones: Key[Milestones] = Key("Milestones")  # KG1: her milestones and firsts
before_visit: Key[BeforeVisit] = Key("BeforeVisit")  # KG3: her checklist before a visit
story: Key[Story] = Key("Story")  # KG4: her story, and its grandparent links
help_library: Key[HelpLibrary] = Key("HelpLibrary")  # KL1: ways a small child can help
little_cues: Key[Cues] = Key("Cues")  # KL2: bring-her-in cues
little_routines: Key[PictureRoutines] = Key("PictureRoutines")  # KL3: picture routines
school_jobs: Key[SchoolJobs] = Key("SchoolJobs")  # KS1: her chosen jobs
tween_privacy: Key[TweenPrivacy] = Key("TweenPrivacy")  # KT1: her privacy scopes
together_tiles: Key[TogetherTiles] = Key("TogetherTiles")  # KL4: "she helped", for the day
daycare: Key[Daycare] = Key("Daycare")  # KL6: daycare and sick days
kid_steps: Key[KidSteps] = Key("KidSteps")  # KL7: recipe steps tagged as hers
calm_stories: Key[CalmStories] = Key("CalmStories")  # KL8: calm stories, kept when asked
trip_ready: Key[TripReady] = Key("TripReady")  # VA3: a trip's readiness list
calls: Key[VendorCalls] = Key("VendorCalls")
wall: Key[CozylaTodos] = Key("CozylaTodos")
chart_queue: Key[ChartQueue] = Key("ChartQueue")
lists: Key[Lists] = Key("Lists")
buying: Key[ThingsToBuy] = Key("ThingsToBuy")
spending: Key[Spending] = Key("Spending")
expenses: Key[Expenses] = Key("Expenses")  # EX1a
expense_sheets: Key[ExpenseSheets] = Key("ExpenseSheets")  # EX1b
expense_fill: Key[ExpenseFill] = Key("ExpenseFill")  # EX2a
expense_asks: Key[ExpenseAsks] = Key("ExpenseAsks")  # EX2b
expense_sync: Key[ExpenseSync] = Key("ExpenseSync")  # EX4a
takeout: Key[Takeout] = Key("Takeout")  # 35a
safeway: Key[SafewayCart] = Key("SafewayCart")
safeway_orders: Key[SafewayOrders] = Key("SafewayOrders")  # SG1
breaks: Key[Breaks] = Key("Breaks")
body_double: Key[BodyDouble] = Key("BodyDouble")
music: Key[Music] = Key("Music")
burnout: Key[Burnout] = Key("Burnout")
web_search: Key[WebSearch] = Key("WebSearch")
weather: Key[Weather] = Key("Weather")  # WX1
drawings: Key[Drawings] = Key("Drawings")  # DC1
business_hours: Key[BusinessHours] = Key("BusinessHours")
guides: Key[Guides] = Key("Guides")
recipes: Key[Recipes] = Key("Recipes")
recipe_groceries: Key[RecipeGroceries] = Key("RecipeGroceries")
cooking: Key[Cooking] = Key("Cooking")
web_recipes: Key[WebRecipes] = Key("WebRecipes")
cookbook_save: Key[CookbookSave] = Key("CookbookSave")
recipe_ideas: Key[RecipeIdeas] = Key("RecipeIdeas")
taking: Key[Taking] = Key("Taking")
conversation: Key[ConversationMode] = Key("ConversationMode")
focus: Key[Focus] = Key("Focus")
which_list: Key[WhichList] = Key("WhichList")
follow_ups: Key[FollowUps] = Key("FollowUps")
home_connect: Key[HomeConnectAccount] = Key("HomeConnectAccount")
dishwasher: Key[Dishwasher] = Key("Dishwasher")
thinq: Key[ThinqWatcher] = Key("ThinqWatcher")
fridge_device: Key[FridgeDevice] = Key("FridgeDevice")  # FX1: the LG fridge
laundry: Key[Laundry] = Key("Laundry")
maintenance: Key[Maintenance] = Key("Maintenance")
appliances: Key[Appliances] = Key("Appliances")
roborock: Key[RoborockWatcher] = Key("RoborockWatcher")
vacuum: Key[Vacuum] = Key("Vacuum")
tuya: Key[TuyaWatcher] = Key("TuyaWatcher")
feeders: Key[Feeders] = Key("Feeders")
catgenie: Key[CatGenieWatcher] = Key("CatGenieWatcher")
litter_box: Key[LitterBox] = Key("LitterBox")
smarthq: Key[OvenWatcher] = Key("OvenWatcher")  # OV2
oven: Key[OvenControl] = Key("OvenControl")  # OV3
reactions: Key[Reactions] = Key("Reactions")
journal: Key[Journal] = Key("Journal")
talks: Key[Talks] = Key("Talks")  # CV5
google_tasks: Key[GoogleTasksInbox] = Key("GoogleTasksInbox")
contacts: Key[Contacts] = Key("Contacts")  # F66g
routines: Key[Routines] = Key("Routines")
liaison: Key[Liaison] = Key("Liaison")
pairing: Key[Pairing] = Key("Pairing")  # MG2: paired Themis, for moving an account
moves: Key[Moves] = Key("Moves")  # MG3: a member's move to another Themi
family_links: Key[FamilyLinks] = Key("FamilyLinks")  # MG6: a family link after a move
