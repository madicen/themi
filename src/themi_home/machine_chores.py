"""IN17a: the chores a machine brings (moving the laundry, seeing to the vacuum, ticking off the
dishwasher), made once whichever services read the machines. A service that reads one of these
kinds asks for its chores; one that's there already is used."""

from __future__ import annotations

from datetime import timedelta

from themi.modules import ModuleContext
from themi.standard.tasks import TaskBoard
from themi_home import keys
from themi_home.dishwasher import Dishwasher
from themi_home.laundry import Laundry
from themi_home.machines import machines_of
from themi_home.vacuum import Vacuum


def laundry(ctx: ModuleContext) -> Laundry:
    found = ctx.services.maybe(keys.laundry)
    if found is None:
        found = ctx.provide(Laundry(ctx.services, ctx.get(TaskBoard), machines_of(ctx.services)))
        found.install()
        ctx.periodic("laundry.fresh", timedelta(minutes=15), found.check_fresh)
    return found


def dishwasher(ctx: ModuleContext) -> Dishwasher:
    found = ctx.services.maybe(keys.dishwasher)
    if found is None:
        board = ctx.get(TaskBoard)
        found = ctx.provide(Dishwasher(ctx.services, board, machines_of(ctx.services)))
        found.install()
        ctx.periodic("devices.dishwasher_pace", timedelta(hours=1), found.pace)
    return found


def vacuum(ctx: ModuleContext) -> Vacuum:
    found = ctx.services.maybe(keys.vacuum)
    if found is None:
        found = ctx.provide(Vacuum(ctx.services, ctx.get(TaskBoard), machines_of(ctx.services)))
        found.install()
        ctx.periodic("vacuum.wall", timedelta(minutes=1), found.onto_wall)
    return found
