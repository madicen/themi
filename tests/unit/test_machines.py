"""IN16a: the readings every brand fills in, against made-up brands: what's kept, what's told
and how often, and a machine that can't say something."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.accounts import Device
from themi_home.machines import (
    FINISHED,
    IDLE,
    MINUTES_LEFT,
    OFFLINE,
    RUNNING,
    STATE,
    CantRead,
    CycleEvent,
    CycleReading,
    Machines,
    plain,
)

pytestmark = pytest.mark.usefixtures("frozen_clock")

ALL = ("washer", "dryer", "dishwasher")


class Heard:
    def __init__(self, family: SeededFamily, appliance: str | None) -> None:
        self.db = family.db
        self.machines = Machines(family.db)
        self.device = family.store.add_device(family.erin, "acme", "m-1", "Machine", appliance)
        self.events: list[CycleEvent] = []
        self.machines.listen(ALL, self._listen)

    async def _listen(self, event: CycleEvent) -> None:
        self.events.append(event)

    async def says(self, state: str | None, minutes: int | None = None, word: str = "") -> None:
        clock.advance(timedelta(minutes=5))
        await self.machines.heard(self.device, CycleReading(state, minutes, word))

    def told(self) -> list[tuple[str, bool, bool]]:
        return [(e.state, e.began, e.ended) for e in self.events]

    def kept(self) -> str | None:
        return self.db.scalar("SELECT state FROM device_states")

    def runs(self) -> list[tuple[bool, bool]]:
        rows = self.db.query("SELECT ended_at, ends_at FROM appliance_cycles ORDER BY id")
        return [(r["ended_at"] is not None, r["ends_at"] is not None) for r in rows]


async def test_a_change_is_told_once_and_a_run_kept_from_start_to_end(
    family: SeededFamily,
) -> None:
    washer = Heard(family, "washer")
    for state in (IDLE, RUNNING, RUNNING, FINISHED, FINISHED, IDLE):
        await washer.says(state)
    assert washer.told() == [(RUNNING, True, False), (FINISHED, False, True), (IDLE, False, False)]
    assert washer.runs() == [(True, False)]


async def test_the_first_reading_is_only_the_starting_point(family: SeededFamily) -> None:
    washer = Heard(family, "washer")
    await washer.says(RUNNING, 30)
    assert washer.told() == [] and washer.runs() == [] and washer.kept() == RUNNING


async def test_a_dishwasher_already_running_has_started(family: SeededFamily) -> None:
    dishwasher = Heard(family, "dishwasher")
    await dishwasher.says(RUNNING, 30)
    assert dishwasher.told() == [(RUNNING, True, False)] and dishwasher.runs() == [(False, True)]


async def test_not_being_able_to_tell_ends_nothing(family: SeededFamily) -> None:
    washer = Heard(family, "washer")
    await washer.says(IDLE)
    await washer.says(RUNNING)
    await washer.says(None)
    assert washer.kept() == RUNNING  # with nothing to say, the last reading stays
    await washer.says(None, word=OFFLINE)
    assert washer.kept() == OFFLINE and washer.runs() == [(False, False)]
    await washer.says(RUNNING)  # the same wash
    await washer.says(None, word=OFFLINE)
    await washer.says(FINISHED)
    await washer.says(None, word=OFFLINE)
    await washer.says(FINISHED)  # and the same finish
    assert washer.told() == [(RUNNING, True, False), (FINISHED, False, True)]


async def test_a_source_without_a_word_for_finished_still_ends_the_run(
    family: SeededFamily,
) -> None:
    washer = Heard(family, "washer")
    for state in (IDLE, RUNNING, IDLE):
        await washer.says(state)
    assert washer.told()[-1] == (IDLE, False, True)


async def test_another_brands_words_for_the_same_state_arent_a_change(
    family: SeededFamily,
) -> None:
    dishwasher = Heard(family, "dishwasher")
    await dishwasher.says(RUNNING, word="Run")
    await dishwasher.says(RUNNING, word="Pause")
    await dishwasher.says(RUNNING)
    assert len(dishwasher.events) == 1 and dishwasher.runs() == [(False, False)]


async def test_a_machine_nobody_has_named_keeps_its_state_and_no_runs(
    family: SeededFamily,
) -> None:
    unnamed = Heard(family, None)
    await unnamed.says(IDLE)
    await unnamed.says(RUNNING)
    assert unnamed.told() == [] and unnamed.runs() == [] and unnamed.kept() == RUNNING


async def test_one_listener_failing_doesnt_stop_the_next(family: SeededFamily) -> None:
    machines = Machines(family.db)
    device = family.store.add_device(family.erin, "acme", "m-1", "Machine", "dryer")
    heard: list[str] = []

    async def fails(_: CycleEvent) -> None:
        raise RuntimeError("no")

    async def listens(event: CycleEvent) -> None:
        heard.append(event.state)

    machines.listen(ALL, fails)
    machines.listen(ALL, listens)
    await machines.heard(device, CycleReading(IDLE))
    await machines.heard(device, CycleReading(RUNNING))
    assert heard == [RUNNING]


class NoTimer:
    """A brand that never says how long is left."""

    provider = "acme"

    def reports(self, device: Device) -> frozenset[str]:
        return frozenset({STATE})

    async def read(self, device: Device) -> CycleReading:
        return CycleReading(RUNNING)


async def test_a_machine_is_read_by_its_own_brand(family: SeededFamily) -> None:
    machines = Machines(family.db)
    device = family.store.add_device(family.erin, "acme", "m-1", "Machine", "washer")
    assert machines.reports(device) == frozenset()
    with pytest.raises(CantRead):
        await machines.read(device)
    machines.add(NoTimer())
    assert await machines.read(device) == CycleReading(RUNNING, None)
    assert MINUTES_LEFT not in machines.reports(device)


@pytest.mark.parametrize(
    ("word", "means"),
    [("Run", RUNNING), ("Pause", RUNNING), ("Finished", FINISHED), ("Ready", IDLE),
     ("Inactive", IDLE), ("Aborting", IDLE), ("DelayedStart", IDLE), (OFFLINE, None)],
)  # fmt: skip
def test_home_connects_words(word: str, means: str | None) -> None:
    assert plain(word) == means
