"""HH12: households in other countries: their numbers to call, clock and units, never ours."""

from __future__ import annotations

from datetime import time
from pathlib import Path

import pytest

from tests.fixtures.web import csrf_of, sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_first_visit import new_themi
from themi import region
from themi.accounts import SYSTEM, InvalidValue
from themi.accounts.region import RegionSettings, start_in
from themi.accounts.setup import parse_money_to_cents
from themi.core.unsafe import DIRECTORY, SafetySettings
from themi.localtime import time_words
from themi.modules.settings import SNOW, TEMPERATURE
from themi.standard.currency import find_money
from themi_home import keys
from themi_home.spending import SpendingSettings, money

SAID = "I don't want to be here anymore"


def called(country: str, scenario: Scenario) -> SafetySettings:
    start_in(scenario.app.store, country)
    return scenario.app.store.household(SafetySettings)


@pytest.mark.parametrize(
    ("country", "reach", "emergency"),
    [
        ("US", "call or text 988", "911"),
        ("GB", "call 116 123, or text SHOUT to 85258", "999"),
        ("CA", "call or text 988", "911"),
        ("JP", "call 0120-061-338", "119"),
        ("other", f"find someone to talk to at {DIRECTORY}", "your local emergency number"),
    ],
)
async def test_who_to_call_where_they_live(
    scenario: Scenario, country: str, reach: str, emergency: str
) -> None:
    called(country, scenario)
    (reply,) = await scenario.say("Erin", SAID)
    assert f"You can {reach} right now, any hour. If you're in danger, call {emergency}." in reply


async def test_a_country_with_no_line_known_is_asked_for_one(tmp_path: Path) -> None:
    themi, _, code = new_themi(tmp_path)
    async with web_client(themi) as site:  # type: ignore[arg-type]
        page = (await site.get("/claim")).text
        assert "Los_Angeles" not in page.split("<datalist")[0] and "selected" not in page
        form = {"code": code, "household": "H", "name": "Sam"}
        unsaid = await site.post("/claim", data={**form, "timezone": "Europe/Rome"})
        assert unsaid.status_code == 400 and "Choose the country" in unsaid.text
        nowhere = await site.post("/claim", data={**form, "country": "IT", "timezone": ""})
        assert nowhere.status_code == 400 and "which timezone" in nowhere.text
        await site.post("/claim", data={**form, "country": "IT", "timezone": "Europe/Rome"})
        numbers = (await site.get("/claim/numbers")).text
        assert "but no crisis line" in numbers and "988" not in numbers and "911" not in numbers
        csrf = csrf_of(numbers)
        missing = await site.post("/claim/numbers", data={"csrf": csrf, "line": "123"})
        assert missing.status_code == 400 and 'value="123"' in missing.text
        await site.post("/claim/numbers", data={"csrf": csrf, "line": "123", "emergency": "112"})
    kept = themi.app.store.household(SafetySettings)
    assert (kept.reach, kept.emergency) == ("call 123", "112")
    assert themi.app.store.household(RegionSettings).currency == "EUR"


def test_the_clock_is_the_countrys(scenario: Scenario) -> None:
    assert time_words(time(18, 30)) == "6:30 pm" and time_words(time(7)) == "7 am"
    start_in(scenario.app.store, "GB")
    assert time_words(time(18, 30)) == "18:30" and time_words(time(7)) == "07:00"
    scenario.app.store.save_household(SYSTEM, RegionSettings, clock="12")
    assert time_words(time(18, 30)) == "6:30 pm"


async def test_a_reply_is_told_in_their_clock(scenario: Scenario) -> None:
    start_in(scenario.app.store, "GB")
    scenario.primary.queue_text("Hello.")
    await scenario.say("Erin", "Hi")
    assert "they use a 24-hour clock" in str(scenario.primary.requests[-1])


def test_only_confirmed_lines_are_known() -> None:
    """A line is here when its service or government says so; the rest are asked for."""
    known = {c.code for c in region.COUNTRIES.values() if c.line}
    assert known == {"US", "CA", "GB", "IE", "AU", "NZ", "JP", "FR", "DE", "ES", "NL"}
    assert all(c.emergency for c in region.COUNTRIES.values() if c.line)
    assert all(c.currency in region.CURRENCIES for c in region.COUNTRIES.values())


# ----- money ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("country", "said", "shown", "budget"),
    [
        ("US", "$1,250.50", "$1,250.50", "$300.00"),
        ("GB", "£1250.50", "£1,250.50", "£300.00"),
        ("CA", "$1250.50", "$1,250.50", "$300.00"),
        ("DE", "1.250,50", "€1,250.50", "€300.00"),
        ("JP", "¥1250", "¥1,250", "¥300"),
    ],
)
async def test_spending_in_their_money(
    scenario: Scenario, country: str, said: str, shown: str, budget: str
) -> None:
    store = scenario.app.store
    start_in(store, country)
    store.save_household(SYSTEM, SpendingSettings, takeout_budget_cents=300_00)
    spending = scenario.app.services.get(keys.spending)
    spend = spending.log(scenario.member("Erin"), parse_money_to_cents(said), "Merit", "takeout")
    assert money(spend.amount_cents) == shown
    assert shown in spending.takeout_words() and budget in spending.takeout_words()


async def test_the_currency_cant_change_once_theres_money_in_it(scenario: Scenario) -> None:
    store = scenario.app.store
    store.save_household(SYSTEM, RegionSettings, currency="EUR")
    assert region.money(1250) == "€12.50"
    spending = scenario.app.services.get(keys.spending)
    spending.log(scenario.member("Erin"), 500, "Merit", "takeout")
    with pytest.raises(InvalidValue, match="currency can't change"):
        store.save_household(SYSTEM, RegionSettings, currency="GBP")
    store.save_household(SYSTEM, RegionSettings, currency="EUR", clock="24")  # the rest can
    assert region.money(1250) == "€12.50"


def test_a_shared_sign_is_the_households_own(scenario: Scenario) -> None:
    def read(text: str) -> tuple[str, bool, str]:
        (found,) = find_money(text)
        return found.money.currency, found.money.foreign, found.money.words()

    assert read("$12.00") == ("USD", False, "$12.00")
    start_in(scenario.app.store, "CA")
    assert read("$12.00") == ("CAD", False, "$12.00")
    assert read("US$12.00") == ("USD", True, "US$12.00")
    start_in(scenario.app.store, "GB")
    assert read("£12.00") == ("GBP", False, "£12.00")
    assert read("$12.00") == ("USD", True, "US$12.00")
    start_in(scenario.app.store, "JP")
    assert read("¥1,200") == ("JPY", False, "¥1,200")


async def test_the_forms_say_their_sign(scenario: Scenario) -> None:
    start_in(scenario.app.store, "GB")
    async with web_client(scenario) as site:
        await sign_in(scenario, site, "Erin")
        page = (await site.get("/settings/household")).text
    assert "Takeout budget (£)" in page and "($)" not in page
    assert "United Kingdom" in page


# ----- weather ----------------------------------------------------------------------------


async def test_the_weathers_thresholds_in_celsius(scenario: Scenario) -> None:
    start_in(scenario.app.store, "GB")
    async with web_client(scenario) as site:
        await sign_in(scenario, site, "Erin")
        page = (await site.get("/modules/weather")).text
    assert "Hot: a high of at least (°C)" in page and 'value="35.0"' in page
    assert "Snow: at least (cm)" in page and "(°F)" not in page and "(inches)" not in page
    assert "Official warnings only in the United States" in page
    assert TEMPERATURE.kept(35.0) == 95
    assert SNOW.kept(SNOW.shown(0.5)) == pytest.approx(0.5, abs=0.02)
