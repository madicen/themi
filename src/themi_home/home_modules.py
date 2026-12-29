"""CR10a: the home pack's modules that come with one outside service each (the wall,
the appliances, the grocery mirrors, Spotify). Split from connector_modules, which keeps
the ones the work template uses too (Google Tasks, the email audit, travel).

CR2c: the modules that come with one outside service each. OV2 adds the oven (SmartHQ).

Each takes its connector's client or config in its constructor, and is in the module
list only when that service is set up. What the module's feature does lives in its own
file; this one only wires the connector to it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

from themi.channels.kinds import MessageKind
from themi.migration import ownership as own
from themi.modules import (
    AccountNeed,
    LibraryMissing,
    Module,
    ModuleContext,
    ModuleSetup,
    Outside,
    Said,
    as_job,
    icons,
)
from themi.modules.groups import SERVICES
from themi.standard.tasks import TaskBoard
from themi.usage import Limits, Meter
from themi_home import home_groups
from themi_home.connectors.catgenie import CatGenieAccount, CatGenieConfig, CatGenieWatcher
from themi_home.connectors.gkeep import KeepFactory
from themi_home.connectors.homeconnect import (
    HomeConnectAccount,
    HomeConnectClient,
    HomeConnectWatcher,
)
from themi_home.connectors.ourgroceries import GroceryListClient, GroceryMirror
from themi_home.connectors.roborock import RoborockAccount, RoborockLogin, RoborockWatcher
from themi_home.connectors.smarthq import OvenWatcher, SmartHQAccount, SmartHQLogin
from themi_home.connectors.spotify import SpotifyClient, SpotifyLinks
from themi_home.connectors.thinq import ThinqAccount, ThinqConfig, ThinqPush, ThinqWatcher
from themi_home.connectors.tuya import TuyaAccount, TuyaConfig, TuyaWatcher
from themi_home.dishwasher import Dishwasher
from themi_home.feeders import Feeders
from themi_home.groceries import GroceryList
from themi_home.groups import COOKING, GROCERIES, HOME
from themi_home.home_settings import (
    HomeConnectSettings,
    OurGroceriesSettings,
    SpotifySettings,
    ThinqSettings,
)
from themi_home.keep_groceries import KeepGroceries, KeepLinks
from themi_home.laundry import Laundry, LaundrySettings
from themi_home.litter_box import LitterBox
from themi_home.machines import machines_of
from themi_home.music import Music, SpotifyPlayback
from themi_home.oven import OvenControl
from themi_home.oven_status import OvenStatus
from themi_home.pantry import Pantry
from themi_home.vacuum import Vacuum


class SpotifyModule(Module):
    """BD5b: playing their own music, from Spotify."""

    name = "spotify"
    title = "Spotify"
    group = SERVICES
    icon = icons.MUSIC
    actions = ("music",)
    on_shared_screens = ("music",)  # CH4
    summary = "Plays each person's own music from Spotify during tasks."
    outside = Outside("Spotify")
    sample = (
        Said("play my cooking playlist", me=True),
        Said("Playing Cooking on the kitchen speaker."),
        Said("stop after this song", me=True),
        Said("OK, I'll stop after this one."),
    )
    cost = "Free"
    kind = "connector"
    website = "Each person who wants it links Spotify on Accounts (/accounts)."
    needs_accounts = AccountNeed(
        "a Spotify account", "/accounts", "each person", "SELECT 1 FROM spotify_links LIMIT 1"
    )
    tool_groups = (home_groups.MUSIC,)
    settings = SpotifySettings
    preferences = SpotifyPlayback
    migrations = Path(__file__).parent / "spotify_schema"  # MU1: music_watches
    ownership = own.tables(  # MG1
        {
            "music_watches": own.local(),
        }
    )

    def __init__(self, client: SpotifyClient) -> None:
        self.client = client

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        spotify = setup.read(SpotifySettings).config()
        return cls(SpotifyClient(spotify)) if spotify else None

    def install(self, ctx: ModuleContext) -> None:
        store = ctx.services.store
        self.client.tally = ctx.usage_meter(  # UC3: no published limit
            Meter("spotify.requests", "Spotify", "requests", group="Web", order=40)
        )
        links = SpotifyLinks(store.db, store.cipher, self.client)
        music = ctx.provide(Music(ctx.services, links, ctx.scheduler))
        music.install()
        ctx.periodic("music.rearm", timedelta(minutes=1), music.rearm)  # MU1: after a restart
        from themi_home.web import device_pages

        ctx.accounts_section(  # CR17a: their own, after their Google accounts
            "accounts/spotify.html",
            20,
            values=device_pages.spotify_values(ctx.services),
            routes=device_pages.spotify_routes,
        )


def _machines_row(ctx: ModuleContext) -> None:
    """IN16c: one row for all the machines. Each connector adds it, so it's there whichever
    are on, and the page shows it once; its addresses come with the first."""
    from themi_home.web import machine_pages

    there = any(s.template == machine_pages.TEMPLATE for s in ctx.services.accounts_sections)
    ctx.accounts_section(
        machine_pages.TEMPLATE,
        5,
        values=machine_pages.values(ctx.services),
        routes=None if there else machine_pages.routes,
        household=True,
    )


def _row(ctx: ModuleContext, name: str, template: str, order: int) -> None:
    """CR17a: a device's row under Household connections, with the routes behind it."""
    from themi_home.web import device_pages

    ctx.accounts_section(
        template,
        order,
        values=device_pages.row_values(ctx.services, name),
        routes=getattr(device_pages, f"{name}_routes"),
        household=True,
        problems=device_pages.row_problems(ctx.services, name),
    )
    if name != "smarthq":  # its ovens aren't read any other way
        _machines_row(ctx)


def _bought(ctx: ModuleContext) -> Callable[[str], object]:
    pantry = ctx.get(Pantry)
    # Crossed off in the app: bought, and the pantry has it again, like the website's "Got it".
    return lambda name: pantry.set_status(name, "plenty", source="list")


class OurGroceriesModule(Module):
    """The grocery list mirrored to OurGroceries."""

    name = "ourgroceries"
    title = "OurGroceries"
    group = GROCERIES
    icon = icons.LISTS
    summary = "Shows the grocery list in the OurGroceries app too, kept in step both ways."
    outside = Outside("OurGroceries")
    cost = "Unofficial: may stop working"
    kind = "connector"
    settings = OurGroceriesSettings
    requires = ("groceries", "pantry")

    def __init__(self, client: GroceryListClient) -> None:
        self.client = client

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        from themi_home.connectors.ourgroceries import OurGroceriesClient

        grocery = setup.read(OurGroceriesSettings).config()
        return cls(OurGroceriesClient(grocery)) if grocery else None

    async def check(self) -> str | None:
        try:
            await self.client.items()
        except Exception as exc:  # whatever went wrong, said once, for Test
            return f"OurGroceries didn't open the list: {exc}"
        return None

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.connectors.ourgroceries import OurGroceriesClient

        tally = ctx.usage_meter(  # UC3: unofficial, no published limit
            Meter("ourgroceries.calls", "OurGroceries", "calls", group="Devices", order=60)
        )
        if isinstance(self.client, OurGroceriesClient):  # not a fake list
            self.client.tally = tally
        mirror = GroceryMirror(ctx.services.store.db, self.client, bought=_bought(ctx))
        ctx.periodic("groceries.mirror", timedelta(minutes=1), mirror.sync)


class KeepModule(Module):
    """GK1, GK2: groceries said to Google Home, from Google Keep. Does nothing until someone
    runs `themi keep link`."""

    name = "keep"
    title = "Google Keep shopping list"
    group = GROCERIES
    icon = icons.MICROPHONE
    summary = "Groceries said to a Google speaker come into the grocery list."
    outside = Outside("Google")
    cost = "Unofficial: may stop working"
    kind = "connector"
    website = "Each person who wants it runs `themi keep link <name>` on the server."
    needs_accounts = AccountNeed(
        "a Google Keep list, with `themi keep link <name>` on the server",
        "/accounts",
        "each person",
        "SELECT 1 FROM keep_accounts LIMIT 1",
        already="A Google Keep list is linked, and isn't being read.",
    )
    requires = ("groceries", "pantry")

    def __init__(self, factory: KeepFactory) -> None:
        self.factory = factory

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        from themi_home.connectors.gkeep import GKeepAccount, installed

        if not installed():  # F83g: said once, at the start; no job fails every 2 minutes
            raise LibraryMissing("gkeepapi", "keep")
        return cls(GKeepAccount)

    def install(self, ctx: ModuleContext) -> None:
        store = ctx.services.store
        from_keep = KeepGroceries(
            store.db,
            KeepLinks(store.db, store.cipher),
            ctx.get(GroceryList),
            self.factory,
            bought=_bought(ctx),
        )
        ctx.periodic("groceries.keep", timedelta(minutes=2), from_keep.sync)


class HomeConnectModule(Module):
    """H1: the dishwasher, through Home Connect."""

    name = "home_connect"
    title = "Dishwasher (Home Connect)"
    group = HOME
    icon = icons.DISHWASHER
    actions = ("dishwasher_done",)
    on_shared_screens = ("dishwasher_done",)  # CH4
    summary = "Knows when a Bosch or Siemens dishwasher runs, and offers to tick it off."
    outside = Outside("Home Connect's cloud")
    sample = (
        Said('The dishwasher started at 8:40 pm. Check off "Run the dishwasher"?'),
        Said("yes", me=True),
        Said("Checked off Run the dishwasher."),
    )
    cost = "Free"
    kind = "connector"
    website = "An admin links Home Connect on Accounts (/accounts)."
    needs_accounts = AccountNeed(
        "the Home Connect account", "/accounts", "an admin", "SELECT 1 FROM home_connect_account"
    )
    settings = HomeConnectSettings
    requires = ("tasks",)

    def __init__(self, client: HomeConnectClient) -> None:
        self.client = client

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        config = setup.read(HomeConnectSettings).config()
        return cls(HomeConnectClient(config)) if config else None

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        self.client.tally = ctx.usage_meter(  # UC3: about 290 a day for the dishwasher
            Meter(
                "homeconnect.calls", "Home Connect", "calls", group="Devices", order=10,
                limits=Limits(per_day=1000, resets="UTC", source="developer.home-connect.com",
                              checked="2026-11"),
            )
        )  # fmt: skip
        account = HomeConnectAccount(s.store.db, s.store.cipher, self.client)
        ctx.provide(account)
        machines = machines_of(s)
        watcher = ctx.provide(HomeConnectWatcher(s.store, account, machines))
        dishwasher = ctx.provide(Dishwasher(s, ctx.get(TaskBoard), machines))
        dishwasher.install()
        ctx.periodic("devices.dishwasher", timedelta(minutes=5), watcher.poll)
        ctx.periodic("devices.dishwasher_pace", timedelta(hours=1), dishwasher.pace)
        _row(ctx, "home_connect", "accounts/home_connect.html", 10)  # CR17a


class ThinqModule(Module):
    """30: the washer and dryer, through LG ThinQ, and laundry that's waiting; FX1: the
    fridge rides the same link (`lg_fridge`)."""

    name = "thinq"
    message_kinds = (MessageKind("laundry", "capacity", held_by=("laundry", "burnout", "trip")),)
    title = "LG ThinQ"
    group = HOME
    icon = icons.SHIRT
    summary = "The LG washer, dryer and fridge."
    outside = Outside("LG's ThinQ cloud")
    sample = (
        Said("The washer finished at 11:20 am. Into the dryer now, or later?"),
        Said("moved it", me=True),
    )
    cost = "Free"
    kind = "connector"
    website = "An admin adds the ThinQ token on Accounts (/accounts)."
    needs_accounts = AccountNeed(
        "the LG ThinQ token", "/accounts", "an admin", "SELECT 1 FROM thinq_account"
    )
    household = LaundrySettings
    settings = ThinqSettings
    requires = ("tasks",)

    def __init__(self, config: ThinqConfig) -> None:
        self.config = config

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        import dataclasses

        from themi_home.connectors.thinq import mqtt

        thinq = setup.read(ThinqSettings).config()
        return cls(dataclasses.replace(thinq, mqtt=mqtt.available()))

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        account = ThinqAccount(s.store.db, s.store.cipher, self.config)
        account.tally = (
            ctx.usage_meter(  # UC3: about 580 a day for a washer and a dryer; no limit known
                Meter("thinq.calls", "LG ThinQ", "calls", group="Devices", order=20)
            )
        )
        machines = machines_of(s)
        push = ThinqPush(account, self.config.mqtt)
        watcher = ThinqWatcher(s.store, account, push, machines)
        ctx.provide(watcher)
        ctx.periodic("devices.thinq", timedelta(minutes=5), watcher.poll)
        ctx.periodic("devices.thinq_push", timedelta(minutes=1), watcher.listen)
        ctx.on_shutdown("thinq.push", as_job(watcher.push.reset))
        laundry = ctx.provide(Laundry(s, ctx.get(TaskBoard), machines))
        laundry.install()
        ctx.periodic("laundry.fresh", timedelta(minutes=15), laundry.check_fresh)
        _row(ctx, "thinq", "accounts/thinq.html", 20)  # CR17a


class RoborockModule(Module):
    """V1: the robot vacuum, through Roborock."""

    name = "roborock"
    message_kinds = (MessageKind("vacuum", "capacity", held_by=("vacuum", "burnout", "trip")),)
    title = "Robot vacuum (Roborock)"
    group = HOME
    icon = icons.VACUUM
    actions = ("vacuum_home", "vacuum_done")
    on_shared_screens = ("vacuum_home", "vacuum_done")  # CH4
    summary = "Says when the robot vacuum is stuck or needs emptying."
    outside = Outside("Roborock's cloud")
    sample = (
        Said("The vacuum's stuck in the living room. Free it and pop it back on the dock?"),
        Said("fixed it", me=True),
        Said("Cleared the vacuum's alert."),
    )
    cost = "Unofficial: may stop working"
    kind = "connector"
    website = "An admin signs in to Roborock on Accounts (/accounts)."
    needs_accounts = AccountNeed(
        "the Roborock account", "/accounts", "an admin", "SELECT 1 FROM roborock_account"
    )
    requires = ("tasks",)

    def __init__(self, login: RoborockLogin) -> None:
        self.login = login

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        from themi_home.connectors.roborock import library

        login = library.available()  # the unofficial library, when it's installed
        if login is None:
            raise LibraryMissing("roborock", "roborock")
        return cls(login)

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        account = RoborockAccount(s.store.db, s.store.cipher, self.login)
        watcher = RoborockWatcher(s.store, account, machines_of(s))
        ctx.provide(watcher)
        ctx.on_shutdown("roborock", account.close)  # its MQTT session ignores a plain cancel
        ctx.periodic("devices.vacuum", timedelta(minutes=1), watcher.poll)
        vacuum = ctx.provide(Vacuum(s, ctx.get(TaskBoard), watcher.machines, watcher))
        vacuum.install()
        ctx.periodic("vacuum.wall", timedelta(minutes=1), vacuum.onto_wall)
        _row(ctx, "roborock", "accounts/roborock.html", 30)  # CR17a


class TuyaModule(Module):
    """32: the pet feeders, through Tuya's cloud."""

    name = "tuya"
    message_kinds = (MessageKind("feeder", "capacity", held_by=("feeders", "burnout", "trip")),)
    title = "Pet feeders (SmartLife)"
    group = HOME
    icon = icons.BOWL
    actions = ("pet_feed",)
    on_shared_screens = ("pet_feed",)  # CH4
    summary = "Says when a pet feeder runs low on food or gets stuck."
    outside = Outside("Tuya's cloud")
    sample = (
        Said("has the cat been fed?", me=True),
        Said("Yes, the feeder ran at 7:00 this morning."),
        Said("The cat feeder is running low on food. Top it up when you can?"),
    )
    cost = "Free, renewed monthly"
    kind = "connector"
    website = "An admin links the feeders on Accounts (/accounts)."
    needs_accounts = AccountNeed(
        "the SmartLife feeders", "/accounts", "an admin", "SELECT 1 FROM tuya_account"
    )
    requires = ("tasks",)

    def __init__(self, config: TuyaConfig) -> None:
        self.config = config

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        return cls(TuyaConfig())

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        account = TuyaAccount(s.store.db, s.store.cipher, self.config)
        account.tally = ctx.usage_meter(  # UC3: about 170 a day a feeder; no limit known
            Meter("tuya.calls", "Tuya feeders", "calls", group="Devices", order=30)
        )
        watcher = TuyaWatcher(s.store, account, machines_of(s))
        ctx.provide(watcher)
        ctx.on_shutdown("tuya", account.close)
        ctx.periodic("devices.feeders", timedelta(minutes=10), watcher.poll)
        feeders = ctx.provide(Feeders(s, ctx.get(TaskBoard), watcher.machines, watcher))
        feeders.install()
        ctx.periodic("feeders.snapshot", timedelta(hours=1), feeders.snapshot)  # VA4
        _row(ctx, "tuya", "accounts/tuya.html", 40)  # CR17a


class CatGenieModule(Module):
    """CG1a: the litter box, through CatGenie's cloud."""

    name = "catgenie"
    message_kinds = (MessageKind("litter_box", "capacity", held_by=("litter", "burnout", "trip")),)
    title = "CatGenie litter box"
    group = HOME
    icon = icons.CAT
    actions = ("litter_box_control",)
    on_shared_screens = ("litter_box_control",)  # CH4
    summary = "Says when the litter box has an error or its sani-solution runs low."
    outside = Outside("CatGenie's cloud")
    sample = (
        Said(
            "The litter box is running low on sani-solution. Swap in a new cartridge when you can?"
        ),
        Said("done, put a new one in", me=True),
    )
    cost = "Unofficial: may stop working"
    kind = "connector"
    website = "An admin links the litter box on Accounts (/accounts)."
    needs_accounts = AccountNeed(
        "the CatGenie litter box", "/accounts", "an admin", "SELECT 1 FROM catgenie_account"
    )
    requires = ("tasks",)

    def __init__(self, config: CatGenieConfig) -> None:
        self.config = config

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        return cls(CatGenieConfig())

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        account = CatGenieAccount(s.store.db, s.store.cipher, self.config)
        account.tally = ctx.usage_meter(  # UC3: about 290 a day; no limit known
            Meter("catgenie.calls", "CatGenie", "calls", group="Devices", order=40)
        )
        watcher = CatGenieWatcher(s.store, account, machines_of(s))
        ctx.provide(watcher)
        ctx.on_shutdown("catgenie", account.close)
        ctx.periodic("devices.litter_box", timedelta(minutes=10), watcher.poll)
        litter = ctx.provide(LitterBox(s, ctx.get(TaskBoard), watcher.machines, watcher))
        litter.install()
        ctx.periodic("litter_box.snapshot", timedelta(hours=1), litter.snapshot)  # VA4
        _row(ctx, "catgenie", "accounts/catgenie.html", 50)  # CR17a


class SmartHQModule(Module):
    """OV2: the family's GE range (two ovens), through SmartHQ."""

    name = "smarthq"
    message_kinds = (MessageKind("oven", "receptivity"),)
    title = "Oven (SmartHQ)"
    group = HOME
    icon = icons.OVEN
    actions = ("oven_heat", "oven_timer", "oven_off")
    on_shared_screens = ("oven_heat", "oven_timer", "oven_off")  # CH4
    also_in = (COOKING,)
    summary = "Reads the range's two ovens, and preheats or turns them off when asked."
    outside = Outside("GE's SmartHQ cloud")
    sample = (
        Said("preheat the lower oven to 400", me=True),
        Said("The lower oven is preheating to 400°F."),
        Said("The lower oven's preheated to 400°F."),
    )
    cost = "Unofficial: may stop working"
    kind = "connector"
    website = "An admin signs in to SmartHQ on Accounts (/accounts)."
    needs_accounts = AccountNeed(
        "the SmartHQ account", "/accounts", "an admin", "SELECT 1 FROM smarthq_account"
    )
    migrations = Path(__file__).parent / "smarthq_schema"
    ownership = own.tables(  # MG1
        {
            "oven_actions": own.HOUSEHOLD,
            "oven_heatups": own.HOUSEHOLD,
            "oven_kitchen_timers": own.HOUSEHOLD,
            "oven_readings": own.HOUSEHOLD,
            "oven_timers": own.HOUSEHOLD,
            "ovens": own.HOUSEHOLD,
            "smarthq_account": own.HOUSEHOLD,
        }
    )

    def __init__(self, login: SmartHQLogin) -> None:
        self.login = login

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        from themi_home.connectors.smarthq import library

        login = library.available()  # the unofficial library, when it's installed
        if login is None:
            raise LibraryMissing("gehomesdk", "smarthq")
        return cls(login)

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        account = SmartHQAccount(s.store.db, s.store.cipher, self.login)
        watcher = ctx.provide(OvenWatcher(account))
        ctx.on_shutdown("smarthq", account.close)  # its websocket runs until closed
        ctx.periodic("devices.oven", timedelta(seconds=30), watcher.poll)
        from themi.core.approvals import ApprovalsUI

        oven = ctx.provide(OvenControl(s, watcher, ctx.get(ApprovalsUI)))  # OV3
        oven.install()
        machines_of(s).owners["oven"] = OvenStatus(s.store, watcher)
        from themi_home.kitchen_wall import oven_timers

        ctx.wall(oven_timers(oven))
        ctx.periodic("oven.left_on", timedelta(minutes=5), oven.left_on)
        _row(ctx, "smarthq", "accounts/smarthq.html", 60)
