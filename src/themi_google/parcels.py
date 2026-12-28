"""PT3, PT4: the Parcels module (the Themi Package Tracking Plan).

Parcels themselves come from email triage (`Deliveries`, WL8 and PT2), which works without
this module. Turning it on adds:

- the carriers' alert emails, through its setup guide (`setup/parcels.md`: USPS Informed
  Delivery, UPS My Choice, FedEx Delivery Manager), PT3;
- asking UPS and USPS themselves, with a free developer app's keys for each (PT4), on a
  schedule (PT5). Without keys, or with "Ask the carriers" off, it asks no one.

Each carrier's requests are counted on the usage card (UC3): UPS publishes no limit for
its free Tracking API; USPS's new apps reportedly start at 60 an hour (a vendor's figure;
USPS shows the real one in the app's portal).
"""

from __future__ import annotations

from dataclasses import replace

import httpx

from themi.channels.kinds import MessageKind
from themi.connectors.carriers import Carrier, CarrierError, UpsClient, UspsClient
from themi.connectors.carriers.ups import UPS_URL
from themi.connectors.carriers.usps import USPS_URL
from themi.connectors.search import TavilySearch
from themi.core.connector_settings import SearchSettings
from themi.modules import Module, ModuleContext, ModuleSetup, Outside, Said, icons
from themi.usage import NO_TALLY, Limits, Meter
from themi_google.deliveries import Deliveries
from themi_google.google_settings import ParcelsSettings
from themi_google.groups import EMAIL
from themi_google.parcel_checks import EVERY, ParcelChecks
from themi_google.parcel_follow_up import EVERY as FOLLOW_EVERY
from themi_google.parcel_follow_up import ParcelFollowUp
from themi_google.parcel_nudges import EVERY as TELL_EVERY
from themi_google.parcel_nudges import ParcelNudges, ParcelsPreferences
from themi_google.parcel_pages import PageBudget, ParcelPages, Resolver, resolve

NAME = "parcels"
UPS_METER = Meter("ups.calls", "UPS tracking", "calls", group="Web", order=40)
USPS_METER = Meter(
    "usps.calls",
    "USPS tracking",
    "calls",
    group="Web",
    order=41,
    limits=Limits(
        per_day=60 * 24,
        resets="UTC",
        source="USPS's default for a new app, 60 an hour (reported; the app's portal has it)",
        checked="2026-11",
    ),
)
NAMES = {"ups": "UPS", "usps": "USPS"}
# PD2: Tavily's credits spent rendering tracking pages, beside search's own on the card.
TAVILY_PARCELS_METER = Meter(
    "tavily.parcels", "Tavily for parcels", "credits", group="Web", order=12
)


class ParcelsModule(Module):
    """Parcels by tracking number, from shipping emails, the carriers' own alerts and (with
    their keys) the carriers themselves."""

    name = NAME
    message_kinds = (MessageKind("parcels", "receptivity"),)
    title = "Parcels"
    group = EMAIL
    icon = icons.PARCEL
    actions = ("parcel_remind", "parcel_problem_remind")
    own_screen_only = ("parcel_remind", "parcel_problem_remind")  # CH4
    summary = (
        "Follows parcels coming to the family by tracking number, from shipping emails and "
        "the carriers' own alerts, and asks UPS and USPS when it has their keys."
    )
    outside = Outside("UPS, USPS and other carriers")
    sample = (
        Said("did the package come yet?", me=True),
        Said("Not yet. The delivery from the bookshop is due today."),
        Said("A delivery from the bookshop came at 2:40 pm."),
    )
    cost = "Free"
    where = "Shipping emails anywhere. USPS's own tracking only in the United States."
    requires = ("email_triage",)
    settings = ParcelsSettings
    preferences = ParcelsPreferences  # PT6b: what Telegram tells each person
    website = "Sign up for the carriers' alert emails (this page's guide)."

    def __init__(
        self,
        carriers: dict[str, Carrier] | None = None,
        settings: ParcelsSettings | None = None,
        tavily: TavilySearch | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver | None = None,
    ) -> None:
        self.carriers: dict[str, Carrier] = dict(carriers or {})
        self.parcel_settings = settings or ParcelsSettings()
        self.tavily = tavily  # PD2: renders pages that need a browser; None: plain only
        self.transport = transport  # tests: the fake page server
        self.resolver = resolver

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        s = setup.read(ParcelsSettings)
        return cls(carriers_from(s), s, tavily_from(setup))

    async def check(self) -> str | None:
        """Test: a token from each carrier with keys. None when every one works."""
        if not self.carriers:
            return (
                "No carrier keys yet: add UPS's or USPS's to ask them "
                "(parcels from email work without)."
            )
        problems = []
        for name, carrier in self.carriers.items():
            try:
                await carrier.check()
            except CarrierError as exc:
                problems.append(f"{NAMES.get(name, name)}: {exc}")
        return "; ".join(problems) or None

    def install(self, ctx: ModuleContext) -> None:
        meters = {"ups": UPS_METER, "usps": USPS_METER}
        for name, carrier in self.carriers.items():
            if name in meters and hasattr(carrier, "tally"):
                carrier.tally = ctx.usage_meter(meters[name])  # type: ignore[attr-defined]
        deliveries = ctx.get(Deliveries)
        pages = budget = None
        if self.parcel_settings.web_lookups:  # PD2, PD3
            share = self.parcel_settings.web_credits
            budget = PageBudget(ctx.services.usage, share)
            tally = NO_TALLY
            if self.tavily is not None:
                limits = Limits(per_month=share, resets="UTC", source="the Parcels page")
                tally = ctx.usage_meter(replace(TAVILY_PARCELS_METER, limits=limits))
            pages = ctx.provide(
                ParcelPages(
                    deliveries,
                    self.tavily,
                    tally=tally,
                    transport=self.transport,
                    resolver=self.resolver or resolve,
                    may_render=budget.allows,
                )
            )
        follow = ctx.maybe(ParcelFollowUp)
        if pages is not None and follow is not None:  # PD5: after Not there, a later look
            follow.pages = pages
            ctx.periodic("parcels.follow_up", FOLLOW_EVERY, follow.run)
        carriers = self.carriers if self.parcel_settings.ask_carriers else {}
        checks = ctx.provide(ParcelChecks(deliveries, carriers, pages, budget))
        if carriers or pages is not None:  # PT5, PD2: on a schedule
            ctx.periodic("parcels.check", EVERY, checks.run)
        nudges = ctx.provide(ParcelNudges(ctx.services, deliveries))  # PT6b
        nudges.install()
        ctx.periodic("parcels.tell", TELL_EVERY, nudges.run)


def tavily_from(setup: ModuleSetup) -> TavilySearch | None:
    """PD2: Tavily, with the web search module's key, for pages that need rendering."""
    try:
        key = setup.read(SearchSettings, "web_search").tavily_api_key
    except Exception:  # no usable search settings: plain fetches only
        return None
    return TavilySearch(key) if key is not None else None


def carriers_from(s: ParcelsSettings) -> dict[str, Carrier]:
    """The carriers the settings have keys for."""
    carriers: dict[str, Carrier] = {}
    if s.ups_client_id and s.ups_client_secret is not None:
        carriers["ups"] = UpsClient(
            s.ups_client_id, s.ups_client_secret, base_url=s.ups_url or UPS_URL
        )
    if s.usps_consumer_key and s.usps_consumer_secret is not None:
        carriers["usps"] = UspsClient(
            s.usps_consumer_key, s.usps_consumer_secret, base_url=s.usps_url or USPS_URL
        )
    return carriers
