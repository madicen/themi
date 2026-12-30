"""The wall (WL1): a page for the Cozyla frame, signed in as the household.

In the home pack, not the core: the core's standard modules never name the wall (CR21b).

The Themi Wall Plan is the design. This prompt is the module and the frame's sign-in:

- An admin presses Pair a frame on `/wall/frames` and gets a 6-digit code, good for 10
  minutes and once. The frame opens `/wall/pair` and types it, and gets its own cookie.
- A frame belongs to the household, not a person. Its cookie (`themi_wall`) is not a
  website session, so every other page answers it as signed out; it reaches only the wall.
- It doesn't run out with use. The admin page lists frames with when each was last seen,
  and Revoke signs one out at its next request.
- Five wrong codes in ten minutes stop pairing for ten minutes.
- The frame's token and the pairing code are kept only as hashes, never logged.
- A member's own session can open `/wall` too, for a look from a phone.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import APIRouter, Request

from themi.channels.kinds import MessageKind
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, icons
from themi.modules.groups import ADMIN_PAGES, FAMILY_PAGES, YOUR_DAY
from themi.modules.web import MenuEntry
from themi.web.welcome import Step
from themi_home import wall_talk, wall_visits
from themi_home.wall_columns import WallColumns
from themi_home.wall_desk import Desk
from themi_home.wall_devices import WALL_COOKIE, WallDevices
from themi_home.wall_taps import TAP, WallTaps
from themi_home.wall_view import WallSettings
from themi_home.web import (
    wall_app_pages,
    wall_calendar_pages,
    wall_focus_pages,
    wall_frame_pages,
    wall_home_pages,
    wall_list_pages,
    wall_note_pages,
    wall_talk_pages,
    wall_task_pages,
    wall_visit_pages,
)

if TYPE_CHECKING:
    from themi.web.kit import Kit

NAME = "wall"


def routes(kit: Kit) -> APIRouter:
    """A router per view, sharing the `Desk`, and the taps on what modules bring (AR7)."""
    router = APIRouter()
    desk = Desk(kit)
    talkers = wall_talk_pages.Talkers(desk)
    for found in (
        wall_home_pages.routes(desk),
        wall_task_pages.routes(desk),
        wall_calendar_pages.routes(desk),
        wall_talk_pages.routes(desk, talkers),
        wall_focus_pages.routes(desk, talkers),
        wall_list_pages.routes(desk),
        wall_note_pages.routes(desk),
        wall_frame_pages.routes(desk),
        wall_app_pages.routes(desk),
        wall_visit_pages.routes(desk),
        *(part.routes(desk) for part in desk.services.wall_parts if part.routes is not None),
    ):
        router.include_router(found)
    return router


def on_a_frame(devices: WallDevices) -> Callable[[Request], bool]:
    """AP8b: a request from a paired frame, whoever's signed in on it."""
    return lambda request: devices.device(request.cookies.get(WALL_COOKIE)) is not None


def screen_step(devices: WallDevices) -> Step:
    """TP7: the wall's step on a new Themi's welcome page."""
    return Step(
        "wall",
        "Put the wall on a screen",
        "A tablet or an old computer on the kitchen wall. Pair it with a code, and it shows "
        "the day for everyone.",
        bool(devices.all()),
        "/wall/frames",
        "Pair it",
        optional=True,
    )


class WallModule(Module):
    """WL1: the wall page for the Cozyla frame, and the frame's own sign-in."""

    name = NAME
    message_kinds = (
        MessageKind("chores", "capacity"),
        MessageKind("todos", "receptivity"),
        MessageKind("wall", "receptivity"),
        MessageKind("kitchen", "receptivity"),
        MessageKind("leave", "receptivity"),
        MessageKind("parcel", "receptivity"),
        wall_visits.KIND,
    )
    title = "Wall"
    group = YOUR_DAY
    icon = icons.FRAMES
    actions = ("wall_tap",)
    on_shared_screens = ("wall_tap",)  # CH4
    summary = (
        "A page for the frame on the wall: today's timeline, each of you and what you share, "
        "and the week ahead."
    )
    outside = STAYS_HOME
    cost = "Free"
    migrations = Path(__file__).parent / "wall_schema"
    ownership = own.tables(  # MG1
        {
            "wall_alert_answers": own.HOUSEHOLD,
            "wall_columns": own.HOUSEHOLD,
            "wall_devices": own.HOUSEHOLD,
            "wall_family_order": own.HOUSEHOLD,
            "wall_hidden_calendars": own.HOUSEHOLD,
            "wall_note_quiet": own.HOUSEHOLD,
            "wall_pairing_codes": own.HOUSEHOLD,
            "wall_pairing_misses": own.HOUSEHOLD,
            "wall_strip_lists": own.HOUSEHOLD,
            "wall_task_order": own.HOUSEHOLD,
            "wall_messages": own.member(choice=own.HISTORY),  # CH3
            "wall_visit_asks": own.local(),  # AP5: good for two minutes
            "wall_files": own.local(),  # pictures Themi sent, for a month
        }
    )
    household = WallSettings  # WL6: when the wall goes quiet for the night
    website = "Pair the frame on Wall frames (/wall/frames), then open /wall/pair on it."

    def install(self, ctx: ModuleContext) -> None:
        ctx.provide(WallDevices(ctx.services.store.db))
        ctx.services.colour_source = WallColumns(ctx.services.store.db)  # DC14: for pictures
        ctx.channel(NAME, ctx.provide(wall_talk.WallChat(ctx.services)))  # CH3
        ctx.executor(TAP, WallTaps(ctx.services).execute)
        visits = ctx.provide(wall_visits.WallVisits(ctx.services))  # AP5
        ctx.services.shared_screens.append(on_a_frame(ctx.services.get(WallDevices)))  # AP8b
        ctx.button(wall_visits.BUTTON, visits.on_button)
        ctx.services.own_screen_buttons.add(wall_visits.BUTTON)
        ctx.services.welcome_steps.append(lambda: screen_step(ctx.services.get(WallDevices)))
        ctx.web(
            routes,
            MenuEntry(  # F66f, idea #290: the wall, from any browser signed in to the site
                "/wall",
                "The wall",
                "What the frame on the wall shows, in a tab of its own",
                60,
                icons.WALL,
                bar_label="Wall",
                heading=FAMILY_PAGES,
                new_tab=True,
            ),
            MenuEntry(
                "/wall/frames",
                "Wall frames",
                "Pair the frame on the wall, or sign one out",
                30,
                icons.FRAMES,
                admin_only=True,
                heading=ADMIN_PAGES,
            ),
        )
