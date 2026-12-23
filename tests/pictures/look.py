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
    chats = [p for p in paths if p.startswith("/chat")]
    paths = [p for p in paths if not p.startswith("/chat")]
    if chats:
        await chat_look(house, chats, out)
    async with page_in_chrome(house, house.member("Erin"), "body", width=1280, height=900) as tab:
        for path in paths:
            await go(tab, path)
            name = path.strip("/").replace("/", "-").replace("?", "-") or "home"
            for size, (width, height, scale) in SIZES.items():
                for dark in (False, True):
                    png = await shot(tab, width, height, scale, dark=dark)
                    (out / f"{name}-{size}{'-dark' if dark else ''}.png").write_bytes(png)


async def chat_look(house: Scenario, paths: list[str], out: Path) -> None:
    """The chat page is the web_chat module's, which the demo family hasn't: the same
    household again with it, and a few messages."""
    from tests.fakes.wiring import family_modules
    from tests.fixtures.chrome import site_in_chrome
    from themi.app import build_app
    from themi.channels.events import Button
    from themi.standard.web_chat import WebChatChannel, WebChatModule

    modules = [m for m in family_modules() if m.name != "telegram"] + [WebChatModule()]
    app = build_app(house.app.db, house.app.store.cipher, None, modules=modules)
    chat = app.services.get(WebChatChannel)
    erin = chat.join(house.member("Erin"))
    chat.store.db.execute(
        "INSERT INTO web_chat_messages (member_id, direction, text, buttons, created_at) "
        "VALUES (?, 'in', 'Can you move the dentist to Friday?', '[]', ?)",
        (erin.id, "2026-10-20T16:00:00+00:00"),
    )
    buttons = [Button("Move it", "x", {}), Button("Leave it", "x", {})]
    await app.channel.send_text(erin, "Friday at 10 is free. Shall I move it?", buttons)
    for path in paths:
        async with site_in_chrome(app, erin, path, ready="#chat-text") as tab:
            name = path.strip("/").replace("/", "-").replace("?", "-")
            for size, (width, height, scale) in SIZES.items():
                for dark in (False, True):
                    png = await shot(tab, width, height, scale, dark=dark)
                    (out / f"{name}-{size}{'-dark' if dark else ''}.png").write_bytes(png)
