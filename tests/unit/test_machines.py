"""IN16a: the readings every brand fills in, against made-up brands: what's kept, what's told
and how often, and a machine that can't say something."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.accounts import Device
from themi.accounts.store import InvalidValue, NotFound, PermissionDenied
from themi_home.machine_readings import FAULT, NOT_DOCKED, STUCK, WATER_EMPTY, VacuumReading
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
    ProblemEvent,
    plain,
)

pytestmark = pytest.mark.usefixtures("frozen_clock")

ALL = ("washer", "dryer", "dishwasher")


class Heard:
    def __init__(self, family: SeededFamily, appliance: str | None) -> None:
        self.db = family.db
        self.machines = Machines(family.store)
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
    machines = Machines(family.store)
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
    name = "Acme"

    def reports(self, device: Device) -> frozenset[str]:
        return frozenset({STATE})

    async def read(self, device: Device) -> CycleReading:
        return CycleReading(RUNNING)


async def test_a_machine_is_read_by_its_own_brand(family: SeededFamily) -> None:
    machines = Machines(family.store)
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


class Needs:
    """A vacuum as a made-up brand reads it."""

    def __init__(self, family: SeededFamily) -> None:
        self.machines = Machines(family.store)
        self.device = family.store.add_device(family.erin, "acme", "v-1", "Robbie", "vacuum")
        self.events: list[ProblemEvent] = []
        self.asked = 0
        self.machines.on_problem("vacuum", self._listen)

    async def _listen(self, event: ProblemEvent) -> None:
        self.events.append(event)

    async def _room(self) -> str:
        self.asked += 1
        return "Kitchen"

    async def shows(self, problems: dict[str, str], sees: set[str]) -> int:
        reading = VacuumReading("cleaning", problems, frozenset(sees))
        return await self.machines.needs(self.device, reading, self._room)

    def told(self) -> list[tuple[str, bool]]:
        told = [(e.kind, e.gone) for e in self.events]
        self.events.clear()
        return told


async def test_a_problem_is_told_when_it_starts_and_when_its_gone(family: SeededFamily) -> None:
    vacuum, sees = Needs(family), {STUCK, FAULT, WATER_EMPTY}
    await vacuum.shows({FAULT: "an old one"}, sees)
    assert vacuum.told() == []  # the starting point
    await vacuum.shows({FAULT: "an old one", STUCK: "it's trapped"}, sees)
    await vacuum.shows({FAULT: "in new words", STUCK: "it's trapped"}, sees)
    assert [(e.kind, e.room) for e in vacuum.events] == [(STUCK, "Kitchen")]
    assert vacuum.asked == 1 and vacuum.told() == [(STUCK, False)]
    await vacuum.shows({}, sees)
    assert vacuum.told() == [(FAULT, True), (STUCK, True)]


async def test_a_source_that_cant_see_a_problem_never_says_its_gone(family: SeededFamily) -> None:
    vacuum = Needs(family)
    await vacuum.shows({}, {STUCK, WATER_EMPTY})
    await vacuum.shows({WATER_EMPTY: "the tank is empty", STUCK: "it's trapped"},
                       {STUCK, WATER_EMPTY})  # fmt: skip
    vacuum.told()
    assert await vacuum.shows({}, {STUCK, NOT_DOCKED}) == 1  # another source, with no water sensor
    assert vacuum.told() == [(STUCK, True)]
    assert vacuum.machines.problems(vacuum.device) == {WATER_EMPTY: "the tank is empty"}
    await vacuum.shows({}, {STUCK, WATER_EMPTY})  # one that can see it says so
    assert vacuum.told() == [(WATER_EMPTY, True)]


async def test_parts_worn_at_the_first_read_are_told_then_changes_only(
    family: SeededFamily,
) -> None:
    vacuum = Needs(family)
    assert await vacuum.machines.worn(vacuum.device, {"f": "filter"}) == 0  # never read yet
    await vacuum.shows({}, {STUCK})
    assert await vacuum.machines.worn(vacuum.device, {"f": "filter"}) == 1  # F115
    assert await vacuum.machines.worn(vacuum.device, {"f": "filter"}) == 0  # told once
    assert await vacuum.machines.worn(vacuum.device, {"b": "main brush"}) == 2
    assert [(e.detail, e.gone) for e in vacuum.events] == [
        ("filter", False),
        ("filter", True),
        ("main brush", False),
    ]


# ----- IN16c: a machine two services have ------------------------------


def test_a_machine_named_later_is_asked_about_too(family: SeededFamily) -> None:
    machines, erin = Machines(family.store), family.erin
    mine = machines.link(erin, "acme", "w-1", "Washer", "washer")
    unnamed = machines.link(erin, "hub", "h-1", "Thing", None)
    assert mine is not None and unnamed is not None  # nobody could say what it is
    assert machines.map(erin, unnamed, "washer") is None
    (waiting,) = machines.waiting()
    assert (waiting.name, waiting.appliance) == ("Thing", "washer")
    assert machines.linked("hub") == {"h-1"} and family.store.list_devices() == [mine]
    # The hub's next washer can't be one it has already
    family.store.source_is(erin, waiting.id, mine.id)
    assert machines.link(erin, "hub", "h-2", "Second washer", "washer") is not None


def test_a_name_without_its_serial_number_stays_so(family: SeededFamily) -> None:
    store, erin = family.store, family.erin
    vacuum = store.add_device(erin, "acme", "SFU8011679", "Whoosh - SFU8011679h", "vacuum")
    store.add_waiting_source(erin, "hub", "vacuum.whoosh", "Vacuum", "vacuum")
    source = store.device_sources()[-1]
    store.source_is(erin, source.id, vacuum.id)
    assert store.use_device_source(erin, source.id).name == "Whoosh"
    assert store.get_device(vacuum.id).external_id == "vacuum.whoosh"


def test_only_an_admin_says_which_machine_is_which(family: SeededFamily) -> None:
    store = family.store
    vacuum = store.add_device(family.erin, "acme", "v-1", "Robbie", "vacuum")
    store.add_waiting_source(family.erin, "hub", "h-1", "Vacuum", "vacuum")
    store.add_waiting_source(family.erin, "hub", "h-2", "Washer", "washer")
    vacuums, washers = store.device_sources()[1:]
    with pytest.raises(PermissionDenied):
        store.source_is(family.husband, vacuums.id, vacuum.id)
    with pytest.raises(PermissionDenied):
        store.use_device_source(family.husband, vacuums.id)
    with pytest.raises(InvalidValue):  # a washer isn't a vacuum
        store.source_is(family.erin, washers.id, vacuum.id)
    with pytest.raises(NotFound):  # not until it's said to be one of theirs
        store.use_device_source(family.erin, vacuums.id)
