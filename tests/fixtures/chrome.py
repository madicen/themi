"""A real (headless) Chrome for the browser tests: one per test process, a fresh browser
context per page.

AR1b: each test started its own Chrome and stopped it again. Now the first page starts one
and later pages share it. A page still shares nothing with
another: a browser context has its own cookies, storage, cache and window, as a private
window does, and is thrown away with the page. `pytest_sessionfinish` (tests/conftest.py)
stops it and deletes its profile."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
import websockets

from tests.integration.test_session_page import init_data
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import Member
from themi.web import HealthSources, create_app
from themi.web.kit import SiteContext

CHROME = shutil.which("google-chrome") or shutil.which("chromium")
CHROME_PROFILE_PREFIX = "themi-chrome-"  # tests/conftest.py sweeps up any a crash left


def stop_chrome(chrome: subprocess.Popen[bytes], profile: str) -> None:
    """Stop Chrome and every helper it started (the network service went on writing into
    the profile after the main process died), then delete its profile."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(chrome.pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        chrome.wait(timeout=10)
    for _ in range(20):  # a helper's last write can land just after the group is killed
        shutil.rmtree(profile, ignore_errors=True)
        if not os.path.exists(profile):
            return
        time.sleep(0.05)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class ChromeError(AssertionError):
    """Chrome wouldn't answer, in its own words."""


class PageLeft(ChromeError):
    """The page was left while it was being asked."""


LEFT = ("navigated or closed", "context was destroyed", "Cannot find context")


class Tab:
    """Just enough of the Chrome DevTools protocol to load a page and run a line in it."""

    def __init__(self, ws: Any, profile: str = "") -> None:
        self.ws = ws
        self.n = 0
        self.profile = profile  # its Chrome's profile folder, deleted when Chrome stops

    async def call(self, method: str, **params: Any) -> dict[str, Any]:
        self.n += 1
        await self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            message = json.loads(await self.ws.recv())
            if message.get("id") == self.n:
                return message

    async def tap(self, x: float, y: float) -> None:
        """A quick press and release, sent together: waiting for the press's answer first let
        a busy machine make the tap a hold (the wall's is 0.45 s)."""
        at = {"x": x, "y": y, "button": "left", "clickCount": 1}
        self.n += 1
        press = {"type": "mousePressed", "buttons": 1, **at}
        await self.ws.send(
            json.dumps({"id": self.n, "method": "Input.dispatchMouseEvent", "params": press})
        )
        await self.call("Input.dispatchMouseEvent", type="mouseReleased", buttons=0, **at)

    async def value(self, expression: str) -> Any:
        answer = await self.call("Runtime.evaluate", expression=expression)
        if "error" in answer:
            said = str(answer["error"].get("message", answer["error"]))
            raise (PageLeft if any(words in said for words in LEFT) else ChromeError)(said)
        return answer["result"]["result"].get("value")


async def until(check: Any, seconds: float = 8) -> Any:
    """What `check` finds, asked again until it finds something, or None. Often at first
    (AR1b: most things are ready within a few hundredths of a second), then ten times a
    second. A page left while it was asked hasn't answered yet."""
    end = time.monotonic() + seconds
    wait = 0.01
    while True:
        try:
            found = await check()
        except PageLeft:
            found = None
        if found:
            return found
        if time.monotonic() >= end:
            return None
        await asyncio.sleep(wait)
        wait = min(wait * 1.5, 0.1)


class Chrome:
    """One running Chrome: its process, its profile folder and its DevTools address."""

    def __init__(self) -> None:
        assert CHROME is not None
        # Its own profile, deleted when it stops (they were left behind, tens of MB each, and
        # filled the disk on 2026-11-10). Chrome's own temp files go in it too.
        self.profile = tempfile.mkdtemp(prefix=CHROME_PROFILE_PREFIX)
        self.errors = tempfile.TemporaryFile()  # noqa: SIM115 - closed in `stop`
        # --no-sandbox: CI runners (Ubuntu 24.04) block the user namespaces Chrome's sandbox
        # needs, so it exited at once there; this Chrome only ever loads our own local page.
        self.process = subprocess.Popen(
            [CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
             "--no-first-run", "--disable-breakpad", "--disk-cache-size=1",
             "--remote-debugging-port=0", f"--user-data-dir={self.profile}", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=self.errors,
            env={**os.environ, "TMPDIR": self.profile},
            start_new_session=True,  # its own process group: its helpers are stopped with it
        )  # fmt: skip

    def running(self) -> bool:
        return self.process.poll() is None

    def address(self) -> str | None:
        """Chrome picks its own debugging port and writes it, with its browser-wide
        DevTools path, to a file once it's listening (port 0: no race)."""
        try:
            port, path = Path(self.profile, "DevToolsActivePort").read_text().split()
        except (OSError, ValueError):
            return None
        return f"ws://127.0.0.1:{port}{path}"

    def stop(self) -> None:
        stop_chrome(self.process, self.profile)
        self.errors.close()

    def said(self) -> str:
        self.errors.seek(0)
        lines = self.errors.read().decode(errors="replace").strip().splitlines()[-3:]
        return f"exit {self.process.poll()}: {' | '.join(lines)}"


_shared: Chrome | None = None


async def shared_chrome() -> tuple[Chrome, str]:
    """This process's Chrome and its DevTools address, started by the first page (and again
    if it died since)."""
    global _shared
    if _shared is not None and not _shared.running():
        stop_shared_chrome()
    if _shared is None:
        _shared = Chrome()
    chrome = _shared

    async def address() -> str | None:
        return chrome.address()

    found = await until(address, seconds=30)
    if not found:  # Chrome couldn't start here: that's the machine, not the page
        said = chrome.said()
        stop_shared_chrome()
        pytest.skip(f"Chrome didn't start ({said})")
    return chrome, found


def stop_shared_chrome() -> None:
    global _shared
    if _shared is not None:
        _shared.stop()
        _shared = None


@contextlib.asynccontextmanager
async def blank_tab(width: int = 0, height: int = 0) -> AsyncIterator[Tab]:
    """An empty tab in a browser context of its own, gone when the block ends."""
    chrome, address = await shared_chrome()
    async with websockets.connect(address, max_size=None) as ws:
        browser = Tab(ws)
        context = (await browser.call("Target.createBrowserContext"))["result"]["browserContextId"]
        try:
            size = {"width": width, "height": height} if width else {}
            made = await browser.call("Target.createTarget", url="about:blank",
                                      browserContextId=context, newWindow=True, **size)  # fmt: skip
            page = (
                f"{address.partition('/devtools/')[0]}/devtools/page/{made['result']['targetId']}"
            )
            async with websockets.connect(page, max_size=None) as page_ws:
                yield Tab(page_ws, chrome.profile)
        finally:
            if chrome.running():
                await browser.call("Target.disposeBrowserContext", browserContextId=context)


@contextlib.asynccontextmanager
async def serving(app: Any) -> AsyncIterator[tuple[Any, int]]:
    """The website for `app`, served for real on a free port: (the ASGI app, its port)."""
    # CI 2026-11-24: a port from `free_port` could be taken by another worker before uvicorn
    # bound it, and uvicorn's `sys.exit` then broke that worker. The socket is bound here and
    # handed over, so there's no gap.
    listening = socket.socket()
    listening.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listening.bind(("127.0.0.1", 0))
    listening.listen()
    port = int(listening.getsockname()[1])
    web = create_app(
        HealthSources(app.db, None, clock.now()),
        SiteContext(app, base_url=f"http://127.0.0.1:{port}", secure_cookies=False),
    )
    server = uvicorn.Server(
        uvicorn.Config(web, host="127.0.0.1", port=port, log_level="warning", lifespan="off")
    )

    async def serve() -> None:
        try:
            await server.serve(sockets=[listening])
        except SystemExit as exc:  # never let uvicorn end the test worker
            raise RuntimeError(f"the test server didn't start (exit {exc.code})") from None

    running = asyncio.create_task(serve())
    try:
        assert await until(lambda: asyncio.sleep(0, server.started))
        yield web, port
    finally:
        server.should_exit = True
        try:
            await running
        finally:
            listening.close()


@contextlib.asynccontextmanager
async def page_in_chrome(
    scenario: Scenario,
    member: Member,
    ready: str = ".session-moves",
    *,
    width: int = 0,
    height: int = 0,
    before: str = "",
    hash: str = "",
) -> AsyncIterator[Tab]:
    """The session page served for real and open in a headless Chrome, signed in as the Mini
    App signs in, its deferred script run (`ready`: what shows once it has; CK1's cook screen
    has `.cook-moves`). `width` and `height`: the window's size (CK7). `before`: a script run
    before the page's own (CK10's faked Telegram); `hash`: added to the address (`#...`)."""
    assert CHROME is not None and member.telegram_user_id is not None
    async with serving(scenario.app) as (web, port):
        # the same app the server has, over ASGI: building another took a third of a second
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=web), base_url="http://themi.test"
        ) as site:
            signed = await site.post(
                "/session/telegram", data={"init_data": init_data(member.telegram_user_id)}
            )
        ticket = signed.json()["ticket"]

        async with blank_tab(width, height) as tab:
            if before:
                await tab.call("Page.enable")
                await tab.call("Page.addScriptToEvaluateOnNewDocument", source=before)
            address = f"http://127.0.0.1:{port}/session?ticket={ticket}"
            await tab.call("Page.navigate", url=address + (f"#{hash}" if hash else ""))
            # session.js is deferred: a tap before it ran was a plain form post that left the
            # page (flaky on a busy CI runner, 2026-11-07). "complete" comes after it has run.
            if width:  # the page's own size, whatever the window's frame takes
                await tab.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                               deviceScaleFactor=1, mobile=False)  # fmt: skip
            assert await until(lambda: tab.value(
                f"document.readyState === 'complete' && !!document.querySelector('{ready}')"
            ))  # fmt: skip
            yield tab


@contextlib.asynccontextmanager
async def site_in_chrome(
    app: Any, member: Member, path: str, ready: str = "body", *, session: str = ""
) -> AsyncIterator[Tab]:
    """WS6: a page of the website open in a headless Chrome, signed in as `member` by the
    site's own cookie (no Telegram needed), once `ready` shows and its scripts have run.
    `session`: the cookie to use in place of a new one (AP5: a visit's)."""
    from themi.web.auth import COOKIE_NAME, WebAuth

    assert CHROME is not None
    async with serving(app) as (_, port), blank_tab() as tab:
        origin = f"http://127.0.0.1:{port}"
        await tab.call("Page.navigate", url=f"{origin}/health")
        session = session or WebAuth(app.store).start_session(member)
        await tab.call("Network.setCookie", name=COOKIE_NAME, value=session, url=origin)
        await tab.call("Page.navigate", url=origin + path)
        assert await until(lambda: tab.value(
            f"document.readyState === 'complete' && !!document.querySelector('{ready}')"
        ))  # fmt: skip
        yield tab
