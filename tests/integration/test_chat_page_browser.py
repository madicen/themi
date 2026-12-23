"""WS6: the Chat page's box in a real (headless) Chrome: Enter sends, Shift and Enter is a
new line, and a suggestion fills the box without sending. Skipped where Chrome isn't installed."""

from __future__ import annotations

from typing import Any

import pytest

from tests.fakes.wiring import family_modules
from tests.fixtures.chrome import CHROME, site_in_chrome, until
from tests.fixtures.family import SeededFamily
from tests.scenarios.harness import ModelBank
from themi.app import build_app
from themi.standard.web_chat import WebChatChannel, WebChatModule

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


async def test_enter_sends_and_shift_enter_is_a_new_line(family: SeededFamily) -> None:
    models = ModelBank()
    modules = [m for m in family_modules() if m.name != "telegram"] + [WebChatModule()]
    app = build_app(family.db, family.store.cipher, None, provider_factory=models, modules=modules)
    models["primary"].queue_text("Noted.")
    erin = family.erin
    chat = app.services.get(WebChatChannel)
    chat.join(erin)
    async with site_in_chrome(app, erin, "/chat", ready="#chat-text") as tab:

        async def until_true(line: str) -> None:
            async def check() -> Any:
                return await tab.value(line)

            assert await until(check), line

        box = "document.getElementById('chat-text')"
        await until_true(f"!!{box}")
        await until_true("!!document.querySelector('script[src*=chat]')")
        await tab.value("document.querySelector('a[data-say]').click()")  # a suggestion
        await until_true(f'{box}.value === "What\'s on tomorrow?"')
        assert chat.messages(erin) == []  # filled, not sent

        await tab.value(f"{box}.value = ''; {box}.focus()")
        await tab.call("Input.insertText", text="Milk")

        async def key(name: str, shift: bool = False) -> None:
            for kind in ("rawKeyDown", "keyUp"):
                await tab.call(
                    "Input.dispatchKeyEvent", type=kind, key=name, code=name,
                    windowsVirtualKeyCode=13, modifiers=8 if shift else 0,
                )  # fmt: skip
            if shift:
                await tab.call("Input.insertText", text="\n")

        await key("Enter", shift=True)
        await tab.call("Input.insertText", text="and eggs")
        await until_true(f"{box}.value === 'Milk\\nand eggs'")
        assert chat.messages(erin) == []  # Shift and Enter: still writing
        await key("Enter")
        await until_true(f"{box}.value === ''")

        async def sent() -> Any:
            return [m.text for m in chat.messages(erin) if m.direction == "in"]

        assert await until(sent)
    assert [m.text for m in chat.messages(erin) if m.direction == "in"] == ["Milk\nand eggs"]
