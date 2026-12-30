"""AP8b: the notifications page in a real browser. Headless Chrome has no push server, so the
browser's own part is faked; the page's is real."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import pytest

from tests.fakes.push_server import Browser
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.chrome import CHROME, site_in_chrome, until
from tests.fixtures.family import SeededFamily
from tests.scenarios.harness import Scenario
from themi.standard import web_chat_push
from themi.standard.web_chat import WebChatModule
from themi.standard.web_chat_push import WebPush

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


@pytest.fixture
async def chatting(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    scenario = Scenario(family, fake_telegram, modules=[*family_modules(), WebChatModule()])
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


async def test_a_press_turns_them_on(chatting: Scenario, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(web_chat_push, "post", lambda url, body, headers: "sent")
    erin, push = chatting.member("Erin"), chatting.app.services.get(WebPush)
    phone = Browser("https://web.push.apple.com/abc").form()
    given = json.dumps({"endpoint": phone["url"],
                        "keys": {"p256dh": phone["key"], "auth": phone["auth"]}})  # fmt: skip
    async with site_in_chrome(chatting.app, erin, "/chat/notifications", "#nope, main") as tab:
        button = "document.querySelector('[data-push-key] button')"
        assert await tab.value(f"!{button}.hidden")
        await tab.value(
            "Notification.requestPermission = function () { return Promise.resolve('granted'); };"
            f"PushManager.prototype.subscribe = function (how) {{ var s = {given};"
            " window.keyed = how.applicationServerKey.length;"
            " return Promise.resolve({ endpoint: s.endpoint, toJSON: function () { return s; } });"
            "}; 1"
        )
        await tab.value(f"{button}.click(); 1")
        on = "document.querySelector('[data-phone] [data-this-one]')"
        assert await until(lambda: tab.value(f"!!{on} && !{on}.hidden"))
        assert await until(lambda: tab.value(f"{button}.hidden"))  # it's on here already
        [kept] = push.phones(erin.id)
        assert await tab.value("localStorage.getItem('themi_push_phone')") == str(kept.id)


async def test_an_iphones_browser_is_sent_to_the_home_screen_first(chatting: Scenario) -> None:
    erin = chatting.member("Erin")
    async with site_in_chrome(chatting.app, erin, "/phone") as tab:
        iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X)"
        await tab.call("Emulation.setUserAgentOverride", userAgent=iphone)
        await tab.call("Page.enable")
        await tab.call("Page.addScriptToEvaluateOnNewDocument", source="delete window.PushManager;")
        await tab.value("location.href = '/chat/notifications'; 1")
        said = "(document.querySelector('[data-push-key] [role=status]') || {}).textContent"
        assert await until(lambda: tab.value(f"({said} || '').includes('Home Screen first')"))
        assert await tab.value("document.querySelector('[data-push-key] button').hidden")
