"""The home pack's keys, with Google's and the core's (`themi.core.keys`, AR5a)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from themi.modules.registry import Key
from themi_google.keys import *  # noqa: F403

if TYPE_CHECKING:
    from themi_cozyla.cozyla_routines import CozylaRoutines
    from themi_home.appliances import Appliances
    from themi_home.baby import BabyLogs
    from themi_home.baby_doses import ChildMedicines
    from themi_home.baby_nights import BabyShifts
    from themi_home.baby_sitter import SitterLinks
    from themi_home.baby_stats import BabyStats
    from themi_home.baby_visits import BabyVisits
    from themi_home.baby_wall import BabyWall
    from themi_home.calls import VendorCalls
    from themi_home.connectors.catgenie import CatGenieWatcher
    from themi_home.connectors.homeassistant import HomeAssistantWatcher
    from themi_home.connectors.homeconnect import HomeConnectWatcher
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
    from themi_home.flight_book import Flights
    from themi_home.flight_follow import FlightFollow
    from themi_home.fridge_device import FridgeDevice
    from themi_home.laundry import Laundry
    from themi_home.liaison import Liaison
    from themi_home.litter_box import LitterBox
    from themi_home.little import HelpLibrary
    from themi_home.little_cues import Cues
    from themi_home.little_daycare import Daycare
    from themi_home.little_kid_steps import KidSteps
    from themi_home.little_routines import PictureRoutines
    from themi_home.little_stories import CalmStories
    from themi_home.little_together import TogetherTiles
    from themi_home.machines import Machines
    from themi_home.maintenance import Maintenance
    from themi_home.meals import Meals
    from themi_home.milestones import Milestones
    from themi_home.milestones_story import Story
    from themi_home.milestones_visit import BeforeVisit
    from themi_home.new_year import NewYear
    from themi_home.oven import OvenControl
    from themi_home.pantry import Pantry
    from themi_home.recipe_groceries import RecipeGroceries
    from themi_home.recipe_ideas import RecipeIdeas
    from themi_home.safeway import SafewayCart
    from themi_home.safeway_orders import SafewayOrders
    from themi_home.santa import Santa
    from themi_home.school import SchoolJobs
    from themi_home.spending import Spending
    from themi_home.stories import Stories
    from themi_home.takeout import Takeout
    from themi_home.trip_ready import TripReady
    from themi_home.trip_supplies import TripSupplies
    from themi_home.tween import TweenPrivacy
    from themi_home.two_homes import TwoHomes
    from themi_home.vacuum import Vacuum
    from themi_home.web_recipes import WebRecipes
    from themi_home.which_list import WhichList

pantry: Key[Pantry] = Key("Pantry")
meals: Key[Meals] = Key("Meals")
baby_logs: Key[BabyLogs] = Key("BabyLogs")  # KB1: the baby's logs
baby_shifts: Key[BabyShifts] = Key("BabyShifts")  # KB3: night shifts
child_medicines: Key[ChildMedicines] = Key("ChildMedicines")  # KB5: her medicines
baby_stats: Key[BabyStats] = Key("BabyStats")  # KB15: her day and week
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
calm_stories: Key[CalmStories] = Key("CalmStories")  # KL8: kept ones, which SY1 takes over
stories: Key[Stories] = Key("Stories")  # SY1: every story, and which are on the wall
trip_ready: Key[TripReady] = Key("TripReady")  # VA3: a trip's readiness list
trip_supplies: Key[TripSupplies] = Key("TripSupplies")  # VA4, WS17: will it last the trip?
flights: Key[Flights] = Key("Flights")  # FL1: the flights followed
flight_follow: Key[FlightFollow] = Key("FlightFollow")  # FL1: follow_flight and its buttons
santa: Key[Santa] = Key("Santa")  # SN1: where he is on Christmas Eve
new_year: Key[NewYear] = Key("NewYear")  # NY1: the ball drop on New Year's Eve
two_homes: Key[TwoHomes] = Key("TwoHomes")  # HH15: a child linked with their other home
calls: Key[VendorCalls] = Key("VendorCalls")
spending: Key[Spending] = Key("Spending")
expenses: Key[Expenses] = Key("Expenses")  # EX1a
expense_sheets: Key[ExpenseSheets] = Key("ExpenseSheets")  # EX1b
expense_fill: Key[ExpenseFill] = Key("ExpenseFill")  # EX2a
expense_asks: Key[ExpenseAsks] = Key("ExpenseAsks")  # EX2b
expense_sync: Key[ExpenseSync] = Key("ExpenseSync")  # EX4a
takeout: Key[Takeout] = Key("Takeout")  # 35a
safeway: Key[SafewayCart] = Key("SafewayCart")
safeway_orders: Key[SafewayOrders] = Key("SafewayOrders")  # SG1
recipe_groceries: Key[RecipeGroceries] = Key("RecipeGroceries")
cooking: Key[Cooking] = Key("Cooking")
web_recipes: Key[WebRecipes] = Key("WebRecipes")
cookbook_save: Key[CookbookSave] = Key("CookbookSave")
recipe_ideas: Key[RecipeIdeas] = Key("RecipeIdeas")
which_list: Key[WhichList] = Key("WhichList")
dishwasher: Key[Dishwasher] = Key("Dishwasher")
machines: Key[Machines] = Key("Machines")  # IN16a: the household's, whatever their brands
home_connect_watcher: Key[HomeConnectWatcher] = Key("HomeConnectWatcher")
thinq: Key[ThinqWatcher] = Key("ThinqWatcher")
fridge_device: Key[FridgeDevice] = Key("FridgeDevice")  # FX1: the LG fridge
laundry: Key[Laundry] = Key("Laundry")
maintenance: Key[Maintenance] = Key("Maintenance")
appliances: Key[Appliances] = Key("Appliances")
home_assistant: Key[HomeAssistantWatcher] = Key("HomeAssistantWatcher")  # IN17a
roborock: Key[RoborockWatcher] = Key("RoborockWatcher")
vacuum: Key[Vacuum] = Key("Vacuum")
tuya: Key[TuyaWatcher] = Key("TuyaWatcher")
feeders: Key[Feeders] = Key("Feeders")
catgenie: Key[CatGenieWatcher] = Key("CatGenieWatcher")
litter_box: Key[LitterBox] = Key("LitterBox")
smarthq: Key[OvenWatcher] = Key("OvenWatcher")  # OV2
oven: Key[OvenControl] = Key("OvenControl")  # OV3
liaison: Key[Liaison] = Key("Liaison")

# What this pack asks the Cozyla pack for, when it's there.
wall_routines: Key[CozylaRoutines] = Key("CozylaRoutines")
