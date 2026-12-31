"""The fakes as the modules' clients, one way for the scenario harness and `make dev` (D5a).

    modules = family_modules(connector_options(gmail=fake_gmail, ...))
    build_app(db, cipher, make_channel, modules=modules)

Pass the fakes a run has; each one given is wired in as the real connector would be, and
the rest are left out, as when a connector isn't set up.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from tests.fakes.carriers import FakeCarriers
from tests.fakes.catgenie import FakeCatGenie
from tests.fakes.cozyla import EMAIL as COZYLA_EMAIL
from tests.fakes.cozyla import PASSWORD as COZYLA_PASSWORD
from tests.fakes.cozyla import FakeCozyla
from tests.fakes.flights import FakeFlights
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.gdocs_api import FakeGdocs
from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.gsheets_api import FakeGsheets
from tests.fakes.gtasks_api import FakeGtasks
from tests.fakes.home_assistant import FakeHomeAssistant
from tests.fakes.home_connect import FakeHomeConnect
from tests.fakes.keep import FakeKeep
from tests.fakes.ourgroceries import FakeOurGroceries
from tests.fakes.people_api import FakePeople
from tests.fakes.rates import FakeRates
from tests.fakes.roborock import FakeRoborock
from tests.fakes.search import FakeSearch
from tests.fakes.smarthq import FakeSmartHQ
from tests.fakes.spotify import FakeSpotify
from tests.fakes.thinq import FakeThinq
from tests.fakes.travel import FakeTravel
from tests.fakes.tuya import FakeTuya
from tests.fakes.weather import FakeWeather
from themi.config import on_clients
from themi.modules import Module
from themi.storage.secrets import Secret
from themi_cozyla.connector import CozylaClient, CozylaConfig
from themi_google.connectors.google import GoogleConfig

WALL_LIST = "Family"  # the Cozyla to-do list Themi syncs
WALL_MEMBERS = ("Erin", "Husband")


def connector_options(
    *,
    google: FakeGoogle | None = None,
    gmail: FakeGmail | None = None,
    gcal: FakeGcal | None = None,
    gtasks: FakeGtasks | None = None,
    gdocs: FakeGdocs | None = None,
    gsheets: FakeGsheets | None = None,
    people: FakePeople | None = None,
    ourgroceries: FakeOurGroceries | None = None,
    cozyla: FakeCozyla | None = None,
    travel: FakeTravel | None = None,
    search: FakeSearch | None = None,
    home_connect: FakeHomeConnect | None = None,
    home_assistant: FakeHomeAssistant | None = None,
    spotify: FakeSpotify | None = None,
    thinq: FakeThinq | None = None,
    roborock: FakeRoborock | None = None,
    tuya: FakeTuya | None = None,
    catgenie: FakeCatGenie | None = None,
    smarthq: FakeSmartHQ | None = None,
    keep: FakeKeep | None = None,
    weather: FakeWeather | None = None,
    rates: FakeRates | None = None,
    carriers: FakeCarriers | None = None,
    flights: FakeFlights | None = None,
    santa: bool = False,
    new_year: bool = False,
    two_homes: bool = False,
    timezone: str = "America/Los_Angeles",
) -> dict[str, tuple[object, ...]]:
    config = google_config(google, gmail, gcal, gtasks, gdocs, gsheets, people)
    clients: dict[str, tuple[object, ...]] = {
        "expected_emails": ((rates or FakeRates()).client(),),  # F50b: never the real one
        "web_search": (search.client() if search else None,),
    }

    def given(name: str, client: object) -> None:
        if client is not None:
            clients[name] = (client,)

    if config is not None:
        for name in ("google", "recipes", "expense_sync"):
            given(name, config)
        given("google_tasks", config.tasks_url)
        given("google_contacts", config.people_url)
        given("parcels", carriers.clients() if carriers else None)  # PT4
    if cozyla is not None:
        wall = cozyla_client(cozyla, timezone)  # one client for both, as in a real start
        given("cozyla_todos", wall)
        given("cozyla_chores", wall)
    given("ourgroceries", ourgroceries)
    given("travel", travel.client() if travel else None)
    given("home_connect", home_connect.client() if home_connect else None)
    given("spotify", spotify.client() if spotify else None)  # BD5b
    given("thinq", thinq.config() if thinq else None)
    given("roborock", roborock)
    given("home_assistant", home_assistant.connect if home_assistant else None)
    given("tuya", tuya.config() if tuya else None)
    given("catgenie", catgenie.config() if catgenie else None)
    given("smarthq", smarthq)  # OV2
    given("keep", keep.connect if keep else None)
    given("weather", weather.client() if weather else None)  # WX1
    if flights is not None:  # FL1: with travel, it needs; FL9: adsb.lol's fake too
        clients["flights"] = (flights.client(), flights.adsb_client())
    if santa:  # SN1: added in Modules, with nothing to connect to
        clients["santa"] = ()
    if new_year:  # NY1: the same
        clients["new_year"] = ()
    if two_homes:  # HH18: the same
        clients["two_homes"] = ()
    return clients


def family_modules(clients: Mapping[str, Sequence[object]] | None = None) -> list[Module]:
    """The family template's modules on these clients (`connector_options`); with none, the
    ones that need no connector. AR5a: built as `make dev` builds them."""
    return on_clients({"web_search": (None,), **(clients or {})})


def google_config(
    google: FakeGoogle | None,
    gmail: FakeGmail | None,
    gcal: FakeGcal | None,
    gtasks: FakeGtasks | None = None,
    gdocs: FakeGdocs | None = None,
    gsheets: FakeGsheets | None = None,
    people: FakePeople | None = None,
) -> GoogleConfig | None:
    config = gmail.config() if gmail else google.config() if google else None
    config = gcal.config(config) if gcal else config
    config = gtasks.config(config) if gtasks else config
    config = gdocs.config(config) if gdocs else config
    config = people.config(config) if people else config  # F66g
    return gsheets.config(config) if gsheets else config


def wall_list(fake: FakeCozyla) -> int:
    """The fake's "Family" list, made if it isn't there yet."""
    for list_id, todo_list in fake.lists.items():
        if todo_list["todoListTitle"] == WALL_LIST:
            return list_id
    return fake.add_list(WALL_LIST)


def cozyla_client(fake: FakeCozyla, timezone: str) -> CozylaClient:
    """A client for the fake wall, which gets the family's members if it hasn't them yet."""
    config = CozylaConfig(COZYLA_EMAIL, Secret(COZYLA_PASSWORD), todo_list=WALL_LIST, chores=True)
    for name in WALL_MEMBERS:
        if not any(m["memberName"] == name for m in fake.members):
            fake.add_member(name)
    return CozylaClient(
        config, timezone=timezone, password_key=fake.public_key, transport=fake.transport
    )
