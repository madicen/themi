"""HH12: where the household is, and what follows from it: its money, its clock, its units and
who to call. A Themi is one household's, so there's one region at a time: `themi.accounts.region`
keeps it, and tells this module when Themi starts and whenever it's changed. Everything that
writes a time of day or an amount asks here, so none of it needs the store.

`COUNTRIES` has a crisis line only where the service itself or its government confirms the number
and that it answers at any hour (checked 2026-12-28; the sources are in the notes of HH12a). For
any other country the household is asked: a guess here could cost someone the call.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal


@dataclass(frozen=True)
class Country:
    code: str  # ISO 3166
    name: str
    currency: str  # ISO 4217
    emergency: str = ""
    line: str = ""  # the crisis line to call
    texts: str = ""  # how to text one: the same number, or another, "SHOUT to 85258"
    fahrenheit: bool = False
    hours24: bool = True


COUNTRIES: dict[str, Country] = {
    c.code: c
    for c in (
        Country("AU", "Australia", "AUD", "000", "13 11 14", "0477 13 11 14", hours24=False),
        Country("AT", "Austria", "EUR", "112"),
        Country("BE", "Belgium", "EUR", "112"),
        Country("BR", "Brazil", "BRL"),
        Country("CA", "Canada", "CAD", "911", "988", "988", hours24=False),
        Country("CZ", "Czechia", "CZK", "112"),
        Country("DK", "Denmark", "DKK", "112"),
        Country("FI", "Finland", "EUR", "112"),
        Country("FR", "France", "EUR", "112", "3114"),
        Country("DE", "Germany", "EUR", "112", "0800 1110111"),
        Country("GR", "Greece", "EUR", "112"),
        Country("HK", "Hong Kong", "HKD", "999", hours24=False),
        Country("HU", "Hungary", "HUF", "112"),
        Country("IN", "India", "INR", "112", hours24=False),
        Country("IE", "Ireland", "EUR", "112", "116 123", "HELLO to 50808"),
        Country("IL", "Israel", "ILS"),
        Country("IT", "Italy", "EUR", "112"),
        Country("JP", "Japan", "JPY", "119", "0120-061-338"),
        Country("MX", "Mexico", "MXN", "911", hours24=False),
        Country("NL", "Netherlands", "EUR", "112", "113"),
        Country("NZ", "New Zealand", "NZD", "111", "1737", "1737", hours24=False),
        Country("NO", "Norway", "NOK", "112"),
        Country("PL", "Poland", "PLN", "112"),
        Country("PT", "Portugal", "EUR", "112"),
        Country("SG", "Singapore", "SGD", hours24=False),
        Country("ZA", "South Africa", "ZAR"),
        Country("KR", "South Korea", "KRW", "119", hours24=False),
        Country("ES", "Spain", "EUR", "112", "024"),
        Country("SE", "Sweden", "SEK", "112"),
        Country("CH", "Switzerland", "CHF", "112"),
        Country("TW", "Taiwan", "TWD", hours24=False),
        Country("TH", "Thailand", "THB"),
        Country("GB", "United Kingdom", "GBP", "999", "116 123", "SHOUT to 85258"),
        Country("US", "United States", "USD", "911", "988", "988", fahrenheit=True, hours24=False),
    )
}
ELSEWHERE = "other"  # a country that isn't listed

# The currencies Themi can count in: how each is written, and its decimals when not two.
CURRENCIES: dict[str, str] = {
    "AUD": "$", "BRL": "R$", "CAD": "$", "CHF": "CHF ", "CNY": "¥", "CZK": "CZK ", "DKK": "DKK ",
    "EUR": "€", "GBP": "£", "HKD": "HK$", "HUF": "HUF ", "ILS": "ILS ", "INR": "₹", "JPY": "¥",
    "KRW": "₩", "MXN": "$", "NOK": "NOK ", "NZD": "$", "PLN": "PLN ", "SEK": "SEK ",
    "SGD": "$", "THB": "THB ", "TWD": "NT$", "USD": "$", "ZAR": "ZAR ",
}  # fmt: skip
NO_DECIMALS = frozenset({"JPY", "KRW"})


@dataclass(frozen=True)
class Region:
    country: str = ""
    currency: str = "USD"
    fahrenheit: bool = True
    hours24: bool = False


_now = Region()


def current() -> Region:
    return _now


def use(region: Region) -> None:
    global _now
    _now = region


# ----- the time of day --------------------------------------------------------------------


def clock(at: time | datetime, *, minutes: bool = False, half: bool = True, gap: str = " ") -> str:
    """ "2:15 pm", "2 pm"; or "14:15", "14:00" on a 24-hour clock. `minutes`: "2:00 pm".
    `half`: False leaves am and pm out, where they're plain. `gap`: before am or pm."""
    if _now.hours24:
        return f"{at.hour:02d}:{at.minute:02d}"
    shown = f"{at.hour % 12 or 12}"
    if at.minute or minutes:
        shown += f":{at.minute:02d}"
    return f"{shown}{gap}{'am' if at.hour < 12 else 'pm'}" if half else shown


# ----- money ------------------------------------------------------------------------------
# Amounts are kept in hundredths, whatever the currency, so one way of adding them up does for
# all. Only how they're written changes: ¥1,200 is 120000 hundredths, and has no decimals.


def sign(currency: str = "") -> str:
    return CURRENCIES.get(currency or _now.currency, f"{currency or _now.currency} ")


def figure(cents: int) -> str:
    """ "12.50", or "1200" for a currency with no decimals: to type over in a form."""
    return f"{cents / 100:.{0 if _now.currency in NO_DECIMALS else 2}f}"


def money(cents: int, *, whole: bool = False) -> str:
    """ "$51.97", "£51.97", "¥1,200". `whole`: to the nearest one ("$52")."""
    plain = whole or _now.currency in NO_DECIMALS
    amount = Decimal(abs(cents)) / 100
    minus = "-" if cents < 0 else ""
    return f"{minus}{sign()}{amount:,.{0 if plain else 2}f}"
