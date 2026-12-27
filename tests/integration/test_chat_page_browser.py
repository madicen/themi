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


# A microphone and recorder that only say what was asked of them.
MIC = """
navigator.mediaDevices.getUserMedia = () =>
  Promise.resolve({ getTracks: () => [{ stop: () => {} }] });
window.MediaRecorder = function () { this.mimeType = "audio/webm"; };
window.MediaRecorder.prototype.start = function () {};
window.MediaRecorder.prototype.stop = function () {
  setTimeout(() => {
    this.ondataavailable({ data: new Blob(["clip"], { type: "audio/webm" }) });
    this.onstop();
  }, 0);
};
true
"""


async def test_the_commands_pictures_and_mic(family: SeededFamily) -> None:
    """CH5: "/" opens the commands and narrows them; a picture pasted is ready to send; the
    mic sends what was said."""
    models = ModelBank()
    modules = [m for m in family_modules() if m.name != "telegram"] + [WebChatModule()]
    app = build_app(family.db, family.store.cipher, None, provider_factory=models, modules=modules)
    chat = app.services.get(WebChatChannel)
    erin = chat.join(family.erin)
    async with site_in_chrome(app, erin, "/chat", ready="[data-chat-mic]") as tab:

        async def until_true(line: str) -> None:
            assert await until(lambda: tab.value(line)), line

        box = "document.getElementById('chat-text')"
        shown = "[...document.querySelectorAll('.chat-commands li:not([hidden])')]"
        await until_true(f"{shown}.length > 3")  # the script has run by the time it's ready
        await tab.value(f"{box}.focus(); true")
        await tab.call("Input.insertText", text="/pend")
        await until_true("document.querySelector('.chat-commands').open")
        await until_true(f"{shown}.map(li => li.dataset.command).join() === '/pending'")
        await tab.value(f"{shown}[0].querySelector('a').click(); true")
        await until_true(f"{box}.value === '/pending '")
        assert await tab.value("document.querySelector('.chat-commands').open") is False

        await tab.value(
            "var d = new DataTransfer();"
            "d.items.add(new File(['x'], 'a.png', {type: 'image/png'}));"
            f"{box}.dispatchEvent(new ClipboardEvent('paste',"
            " {clipboardData: d, bubbles: true, cancelable: true})); true"
        )
        await until_true(
            "/^1 picture to send/.test(document.querySelector('[data-chat-status]').textContent)"
        )
        await tab.value("document.querySelector('[data-chat-status] button').click(); true")
        await until_true("document.querySelector('[data-chat-status]').hidden")

        await tab.value(MIC)
        mic = "document.querySelector('[data-chat-mic]')"
        if await tab.value(f"!{mic}.hidden"):  # headless Chrome offers a microphone here
            await tab.value(f"{mic}.click(); true")
            await until_true(f"{mic}.classList.contains('on')")
            await tab.value(f"{mic}.click(); true")
            assert await until(lambda: _heard(chat, erin))


async def _heard(chat: WebChatChannel, erin: Any) -> bool:
    return any(m.direction == "in" for m in chat.messages(erin))
