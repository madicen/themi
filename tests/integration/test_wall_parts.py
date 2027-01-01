"""AR7: the wall draws what modules bring (`ctx.wall`) without knowing which modules they are."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime

import pytest
from fastapi import APIRouter, Request, Response

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame
from tests.scenarios.harness import Scenario
from themi.modules import Module, ModuleContext, ModuleError
from themi.modules.groups import YOUR_DAY
from themi.modules.wall import WallDesk, WallLayer, WallPart
from themi_home.wall import WallModule
from themi_home.wall_alerts import AlertAnswers, answer_alert, cancel_timer
from themi_home.wall_view import WallView

BRINGS_PARTS = frozenset(
    {
        "children_baby",
        "children_little",
        "children_school",
        "children_tween",
        "new_year",
        "santa",
        "stories",
        "trips",
    }
)
GONE = ("/wall/baby", "/wall/little", "/wall/helped", "/wall/sitter")


class Plants(Module):
    """A made-up module with a card, a tap and a layer."""

    name = "plants"
    title = "Plants"
    summary = "Plants"
    group = YOUR_DAY

    def __init__(self) -> None:
        self.tapped: list[str] = []
        self.asked: list[object] = []
        self.over: WallLayer | None = None

    def install(self, ctx: ModuleContext) -> None:
        def card(asked: object) -> tuple[str, ...]:
            self.asked.append(asked)
            return ("fern",)

        def layer(now: datetime) -> WallLayer | None:
            return self.over

        def routes(desk: WallDesk) -> APIRouter:
            router = APIRouter()

            @router.post("/wall/plants")
            async def water(request: Request) -> Response:
                form = await desk.posted(request)
                if form is None:
                    return desk.gone()
                self.tapped.append(form["plant"])
                return desk.draw(request, "columns", plants="watered")

            return router

        ctx.wall(WallPart("plants", template="wall/_little.html", card=card, routes=routes))
        ctx.wall(WallPart("flood", template="wall/_note.html", layer=layer))
        with pytest.raises(ModuleError, match="wall part plants is taken"):
            ctx.wall(WallPart("plants"))


async def started(
    family: SeededFamily, telegram: FakeTelegram, *extra: Module, without: frozenset[str]
) -> Scenario:
    options = connector_options(timezone=family.family.timezone)
    kept = [m for m in family_modules(options) if m.name not in without]
    scenario = Scenario(family, telegram, modules=[*kept, *extra, WallModule()])
    await scenario.start()
    return scenario


@pytest.fixture
async def bare(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    s = await started(family, fake_telegram, without=BRINGS_PARTS)
    try:
        yield s
    finally:
        await s.stop()


async def test_without_their_modules_there_is_no_card_layer_or_tap(bare: Scenario) -> None:
    async with web_client(bare) as client:
        await frame(bare, client)
        page = await client.get("/wall")
        assert page.status_code == 200
        for part in ("baby", "away"):
            assert f'id="wall-{part}"' not in page.text
            assert (await client.get(f"/wall/part/{part}")).status_code == 404
        csrf = page.text.split('"X-CSRF-Token": "')[1].split('"')[0]
        for path in GONE:
            assert (await client.post(path, data={"csrf": csrf})).status_code == 404
        for part in ("columns", "night", "alerts"):
            assert (await client.get(f"/wall/part/{part}")).status_code == 200


async def test_a_modules_card_and_its_tap(
    family: SeededFamily, fake_telegram: FakeTelegram, monkeypatch: pytest.MonkeyPatch
) -> None:
    plants = Plants()
    s = await started(family, fake_telegram, plants, without=BRINGS_PARTS)
    try:
        screen = WallView(s.app.services).screen()
        assert [(c.name, c.shown) for c in screen.cards] == [("plants", ("fern",))]
        assert [(c.name, c.shown) for c in screen.layers] == [("flood", None)]
        async with web_client(s) as client:
            response = await client.post("/wall/plants", data={"plant": "fern"})
            assert response.status_code == 401  # nobody is looking
            await frame(s, client)
            page = await client.get("/wall")
            csrf = page.text.split('"X-CSRF-Token": "')[1].split('"')[0]
            assert (
                await client.post("/wall/plants", data={"plant": "fern"})
            ).status_code == 403  # no token
            tapped = await client.post("/wall/plants", data={"plant": "fern", "csrf": csrf})
            assert tapped.status_code == 200 and 'id="col-together"' in tapped.text
        assert plants.tapped == ["fern"]
        assert plants.asked[-1] == "watered"  # what the tap asked reaches only its own card
    finally:
        await s.stop()


async def test_a_layer_holds_the_alerts_unless_it_says(
    family: SeededFamily, fake_telegram: FakeTelegram, monkeypatch: pytest.MonkeyPatch
) -> None:
    plants = Plants()
    s = await started(family, fake_telegram, plants, without=BRINGS_PARTS)
    try:
        monkeypatch.setattr(WallView, "alerts", lambda self: ("an alert",))
        view = WallView(s.app.services)
        assert view.screen().alerts == ("an alert",)
        plants.over = WallLayer("water everywhere")
        assert view.screen().alerts == ()
        assert view.screen().layers[0].shown == "water everywhere"
        plants.over = WallLayer("water everywhere", alerts=True)
        assert view.screen().alerts == ("an alert",)
    finally:
        await s.stop()


async def test_without_the_kitchens_modules_the_wall_has_no_timers(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    without = BRINGS_PARTS | {"cooking_timers", "smarthq", "lg_fridge"}
    s = await started(family, fake_telegram, without=without)
    try:
        view = WallView(s.app.services)
        assert view.kitchen_rows() == [] and view.kitchen_mark() == ""
        assert view.screen().alerts == ()
        assert not [c for c in view.columns() if c.part]
    finally:
        await s.stop()


async def test_a_tap_on_an_alert_reaches_the_module_and_is_kept(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    told: list[tuple[str, str]] = []
    stopped: list[str] = []

    async def cancel(key: str) -> bool:
        stopped.append(key)
        return key.startswith("egg:")

    class Eggs(Plants):
        name = "eggs"

        def install(self, ctx: ModuleContext) -> None:
            ctx.wall(WallPart("eggs", answered=lambda k, a: told.append((k, a)), cancel=cancel))

    s = await started(family, fake_telegram, Eggs(), without=BRINGS_PARTS)
    try:
        answer_alert(s.app.services, "egg:1", "got_it")
        assert told == [("egg:1", "got_it")]
        assert AlertAnswers(s.app.services.store.db).given() == {"egg:1": {"got_it"}}
        await cancel_timer(s.app.services, "egg:1")
        assert stopped == ["egg:1"]
    finally:
        await s.stop()
