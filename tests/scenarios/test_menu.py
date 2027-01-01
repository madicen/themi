"""CR4: the menu built from the modules' entries, and pages that come with their module."""

from __future__ import annotations

import httpx

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.scenarios.harness import Scenario
from tests.scenarios.test_module_lists import build
from themi import clock
from themi.app import App
from themi.web import HealthSources, create_app
from themi.web.auth import WebAuth
from themi.web.kit import SiteContext
from themi.web.site import CORE_MENU, Menu

# ST3: the More page, for an admin. Everyone else's has all but ADMIN_ONLY.
GROUPS = [
    (
        "You and Themi",
        [
            ("/week", "My week", "How Themi sees your week"),
            ("/talks", "Talks", "What you've thought through"),  # CV7
            ("/knowledge", "Rules & memory", "What Themi keeps to and remembers"),
            (  # BO6a
                "/running-on-empty",
                "When I'm running on empty",
                "What still comes to you, and what goes to someone else",
            ),
        ],
    ),
    (
        "Kitchen",
        [
            ("/recipes", "Recipes", "The family cookbook, and cooking with Themi"),
            ("/safeway", "Safeway", "The cart helper and remembered products"),
            ("/takeout", "Takeout", "Favourites for nights nobody can cook"),
        ],
    ),
    (
        "Home and family",
        [
            ("/trips/setup", "Trips", "Getting ready, packing and the pet sitter's list"),  # VA11
            ("/maintenance", "Maintenance", "Filters, gutters and other upkeep"),
            ("/spending", "Spending", "Takeout and business expenses"),
            ("/stories", "Stories", "To read, hear or put on the wall"),  # SY1
            ("/guides", "Guides", "Your own cooking charts and how-tos"),
        ],
    ),
    (
        "Settings and accounts",
        [
            ("/settings", "My settings", "Quiet hours, messages, phrasing"),
            ("/people", "Your people", "Your partners, and who Themi may tell"),  # HH3
            ("/phone", "Themi on your phone", "Add it to your Home Screen"),  # AP8a
            ("/ai", "My AI", "Which AI does each job"),
            ("/accounts", "Google accounts", "Gmail, calendars and Google Tasks"),
            ("/accounts#household", "Household connections", "Appliances, vacuum, calendar"),
            ("/tiers", "What Themi does alone", "What asks first and what's automatic"),
            ("/family", "Family", "The household and its people"),
            (  # MG3
                "/migration/move",
                "Move my account",
                "Move your account to another Themi: see what goes and what stays first.",
            ),
        ],
    ),
    (
        "Running Themi",
        [
            # SP4: the Modules page joins the menu
            ("/modules", "Modules", "What Themi can do, and setting it up"),
            ("/admin/usage", "Usage", "What Themi used, against the free tiers"),  # UC5
            (  # MG2
                "/migration",
                "Account migration",
                "Pair with another Themi, and move an account to it.",
            ),
            ("/dev", "Development", "Update or restart the server"),
        ],
    ),
]
ADMIN_ONLY = {
    "/accounts#household",
    "/family",
    "/modules",
    "/admin/usage",
    "/migration",
    "/dev",
}
MEMBER_GROUPS = [
    (title, kept)
    for title, links in GROUPS
    if (kept := [x for x in links if x[0] not in ADMIN_ONLY])
]
MAIN_PAGES = [
    ("/", "Home", "Today, and what's waiting on you"),
    ("/tasks", "Tasks", "Everything to do"),
    ("/lists", "Lists", "Shopping and the other lists"),
]
BAR_LABELS = {
    "/settings": "Settings",
    "/week": "Week",
    "/ai": "AI",
    "/accounts": "Accounts",
    "/knowledge": "Rules",
    "/tiers": "Tiers",
    "/maintenance": "Upkeep",
    "/family": "Family",
    "/dev": "Dev",
}


class Someone:
    def __init__(self, admin: bool) -> None:
        self.id = 0  # MG9: an entry may check who it shows to
        self.is_admin = admin
        self.menu_bar = None


def menu_of(app: App) -> Menu:
    return Menu([*CORE_MENU, *(e for p in app.services.web_pages for e in p.menu)])


async def test_the_family_menu_is_as_it_was(scenario: Scenario) -> None:
    menu = menu_of(scenario.app)
    assert menu.more_groups(Someone(True)) == GROUPS  # type: ignore[arg-type]
    assert menu.more_groups(Someone(False)) == MEMBER_GROUPS  # type: ignore[arg-type]
    assert menu.main_pages() == MAIN_PAGES
    assert menu.default_bar() == ("/", "/tasks", "/lists")
    for href, label in BAR_LABELS.items():
        assert menu.by_href[href].bar_label == label
    assert all(entry.icon for entry in menu.entries)  # ST3: on More too


def site(app: App) -> httpx.AsyncClient:
    web = create_app(
        HealthSources(app.db, None, clock.now()),
        SiteContext(app, base_url="http://themi.test", secure_cookies=False),
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=web), base_url="http://themi.test")


async def test_a_module_left_out_takes_its_page_and_menu_entry_with_it(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    # takeout (35a) and expense_sync (EX4a) need spending, so they're left out with it
    left_out = ("safeway", "spending", "takeout", "expense_sync")
    modules = [m for m in family_modules() if m.name not in left_out]
    app = build(family, fake_telegram, modules)
    async with site(app) as client:
        token = WebAuth(app.store).create_link_token(family.erin)
        await client.post(f"/login/{token}")
        assert (await client.get("/safeway")).status_code == 404
        assert (await client.get("/spending")).status_code == 404
        more = (await client.get("/more")).text
        assert "Safeway" not in more and "Spending" not in more
        assert "Recipes" in more and (await client.get("/recipes")).status_code == 200


def test_two_entries_for_one_page_are_refused() -> None:
    import pytest

    with pytest.raises(ValueError, match="two menu entries for /ai"):
        Menu([*CORE_MENU, next(e for e in CORE_MENU if e.href == "/ai")])
