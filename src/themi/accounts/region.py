"""HH12: the household's country, currency, units and clock, as settings. `themi.region` says what
follows from them; this keeps them, and tells it when they change.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from themi import region
from themi.accounts.household import HouseholdSettings
from themi.accounts.setting import PageHeading, setting

if TYPE_CHECKING:
    from themi.accounts.store import AccountStore

MODULE, SAFETY = "region", "safety"
HEADING = PageHeading("Home, money and services", 130)  # themi.modules.groups.HOUSE_HEADING
CLOCKS = {"12": "6:30 pm", "24": "18:30"}
UNITS = {"us": "°F, inches and mph", "metric": "°C, cm and km/h"}


def country_choices() -> dict[str, str]:
    by_name = sorted(region.COUNTRIES.values(), key=lambda c: c.name)
    return {c.code: c.name for c in by_name} | {region.ELSEWHERE: "Somewhere else"}


class RegionSettings(HouseholdSettings):
    module: ClassVar[str] = MODULE
    row: ClassVar[str] = "region"
    row_title: ClassVar[str] = "Country and units"
    row_heading: ClassVar[PageHeading | None] = HEADING
    row_intro: ClassVar[str] = (
        "Changing the country here leaves the rest as it is, and the numbers under "
        '"If someone sounds unsafe" too: change those as well if you\'ve moved.'
    )

    country: str = setting(
        "", "Country", choices={"": "Not said", **country_choices()}, max_length=5
    )
    currency: str = setting(
        "USD",
        "Currency",
        "What spending and budgets are counted in. It can't change once there are amounts in it.",
        choices={code: code for code in sorted(region.CURRENCIES)},
    )
    units: str = setting("us", "Weather in", choices=UNITS)
    clock: str = setting("12", "Clock", choices=CLOCKS)

    def said(self) -> str:
        return country_choices().get(self.country, "")


def refresh(store: AccountStore) -> None:
    """Tell `themi.region` what's kept: when Themi starts, and after any change."""
    now = store.household(RegionSettings)
    region.use(region.Region(now.country, now.currency, now.units == "us", now.clock == "24"))


def start_in(store: AccountStore, code: str) -> None:
    """A new household's first values, from its country. The crisis line and the emergency
    number are its country's, to be checked by whoever sets Themi up; with none known they're
    left empty, and never another country's."""
    known = region.COUNTRIES.get(code) or region.Country(region.ELSEWHERE, "", "USD")
    for key, value in {
        "country": known.code,
        "currency": known.currency,
        "units": "us" if known.fahrenheit else "metric",
        "clock": "24" if known.hours24 else "12",
    }.items():
        store.set_household_value(MODULE, key, value)
    same = known.line == known.texts  # one number for both
    set_numbers(store, known.line, same, "" if same else known.texts, known.emergency)


def set_numbers(
    store: AccountStore, line: str, takes_texts: bool, texts: str, emergency: str
) -> None:
    store.set_household_value(SAFETY, "line_takes_texts", takes_texts)
    for key, value in {
        "crisis_line": line,
        "crisis_texts": texts,
        "emergency_number": emergency,
    }.items():
        store.set_household_value(SAFETY, key, " ".join(value.split())[:40])
