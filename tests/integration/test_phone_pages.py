"""AP8a: the website as an app on someone's own phone."""

from __future__ import annotations

import re

import httpx
import pytest

from tests.fixtures.chrome import CHROME, blank_tab, serving, until
from tests.fixtures.web import csrf_of, sign_in, visiting, web_client
from tests.scenarios.harness import Scenario
from themi.web.auth import COOKIE_NAME, WebAuth
from themi.web.kit import static_file
from themi.web.phone_pages import NOT_A_LINK, pasted_path

TOKEN = "a" * 43


@pytest.mark.parametrize(
    ("pasted", "path"),
    [
        (f"https://themi.example/login/{TOKEN}", f"/login/{TOKEN}"),
        (f"  Here you go: https://themi.example/login/{TOKEN}\n", f"/login/{TOKEN}"),
        (f"https://evil.example/login/{TOKEN}", f"/login/{TOKEN}"),  # only ever on this site
        ("https://themi.example/join/ABCD2345", "/join/ABCD2345"),
        ("https://themi.example/settings", None),
        ("/login/../settings", None),
        ("", None),
    ],
)
def test_what_a_pasted_link_opens(pasted: str, path: str | None) -> None:
    assert pasted_path(pasted) == path


async def test_the_manifest_and_its_icons_need_no_sign_in(site: httpx.AsyncClient) -> None:
    manifest = (await site.get("/manifest.webmanifest")).json()
    assert manifest["display"] == "standalone" and manifest["scope"] == "/"
    for icon in manifest["icons"]:
        served = await site.get(icon["src"])
        assert served.status_code == 200 and served.headers["content-type"] == "image/png"


async def test_a_link_copied_from_safari_signs_the_app_in(scenario: Scenario) -> None:
    async with web_client(scenario) as safari, web_client(scenario) as app:
        csrf = await sign_in(scenario, safari, "Erin")
        page = (await safari.get("/")).text
        assert 'rel="manifest"' in page and "phone.js" in page
        assert "Add to Home Screen" in (await safari.get("/phone")).text
        made = (await safari.post("/phone/link", data={"csrf": csrf})).text
        link = re.search(r'id="phone-link" value="([^"]+)"', made)
        assert link is not None

        assert "Paste it here" in (await app.get("/signed-out")).text
        wrong = await app.post("/signed-out", data={"link": "hello"})
        assert wrong.status_code == 400 and NOT_A_LINK.split(".")[1].strip() in wrong.text
        go = await app.post("/signed-out", data={"link": link[1]})
        assert go.status_code == 303 and go.headers["location"].startswith("/login/")
        assert "Continue" in (await app.get(go.headers["location"])).text
        await app.post(go.headers["location"])
        assert "Erin" in (await app.get("/")).text


async def test_none_of_it_is_offered_in_a_visit(scenario: Scenario) -> None:
    async with web_client(scenario) as frame:
        csrf = await visiting(scenario, frame, "Erin")
        page = (await frame.get("/")).text
        assert 'rel="manifest"' not in page and "phone.js" not in page
        assert (await frame.get("/phone")).status_code == 403
        assert (await frame.post("/phone/link", data={"csrf": csrf})).status_code == 403


async def test_making_a_link_needs_the_pages_token(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    assert csrf_of((await site.get("/phone")).text)
    assert (await site.post("/phone/link", data={"csrf": "nope"})).status_code == 403


def test_the_worker_keeps_no_page() -> None:
    worker = static_file("sw.js").read_text()
    assert "caches" not in worker and "indexedDB" not in worker


@pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
async def test_the_worker_says_when_themi_cant_be_reached(scenario: Scenario) -> None:
    async with blank_tab() as tab:
        async with serving(scenario.app) as (_, port):
            origin = f"http://127.0.0.1:{port}"
            session = WebAuth(scenario.app.store).start_session(scenario.member("Erin"))
            await tab.call("Page.navigate", url=f"{origin}/health")
            await tab.call("Network.setCookie", name=COOKIE_NAME, value=session, url=origin)
            await tab.call("Page.navigate", url=f"{origin}/phone")
            assert await until(
                lambda: tab.value("!!(navigator.serviceWorker||{}).controller && !!document.title")
            )
            assert "phone" in await tab.value("document.title")
        await tab.call("Page.navigate", url=f"{origin}/tasks")
        said = "(document.querySelector('h1') || {}).textContent"
        assert await until(lambda: tab.value(f'{said} === "Can\'t reach Themi"'))
        # the wall has a worker of its own: this one lets the browser answer
        await tab.call("Page.navigate", url=f"{origin}/wall")
        assert not await until(lambda: tab.value(f'{said} === "Can\'t reach Themi"'), 1)
