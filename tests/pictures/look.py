"""A look at pages, for whoever is changing them: the demo family's pages in a headless Chrome,
wide and on a phone, light and dark, saved where LOOK_OUT says (never into the repo).

    LOOK_OUT=/tmp/look LOOK_PATHS=/,/tasks .venv/bin/python -m pytest tests/pictures/look.py -q -s

Not collected by a test run (the file isn't called `test_*`).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.integration.test_session_page_browser import page_in_chrome
from tests.pictures.readme import at, go, house, shot, wednesday
from tests.scenarios.harness import Scenario
from themi import clock
from themi_home.appliances import Appliances

__all__ = ["house"]

SIZES = {"wide": (1280, 1500, 1), "phone": (390, 1600, 2)}


async def test_look(house: Scenario, fake_gcal: FakeGcal, monkeypatch: pytest.MonkeyPatch) -> None:
    out = Path(os.environ.get("LOOK_OUT", "/tmp/look"))
    out.mkdir(parents=True, exist_ok=True)
    paths = os.environ.get("LOOK_PATHS", "/").split(",")
    await wednesday(house, fake_gcal, at(10, 5), baby=False)
    around = ["Washer: finished at 9:42 am", "Cat Feeder: plenty of food (64% left)"]
    monkeypatch.setattr(Appliances, "at_a_glance", lambda _: around)
    clock.resume()
    async with page_in_chrome(house, house.member("Erin"), "body", width=1280, height=900) as tab:
        for path in paths:
            await go(tab, path)
            name = path.strip("/").replace("/", "-").replace("?", "-") or "home"
            for size, (width, height, scale) in SIZES.items():
                for dark in (False, True):
                    png = await shot(tab, width, height, scale, dark=dark)
                    (out / f"{name}-{size}{'-dark' if dark else ''}.png").write_bytes(png)
