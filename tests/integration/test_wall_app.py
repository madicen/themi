"""AP3: the Themi app's file at /app, and Wall frames saying when a frame's app is older."""

from __future__ import annotations

import subprocess
from pathlib import Path

import httpx
import pytest

from tests.fixtures.web import web_client
from tests.integration.test_wall_fullscreen import AGENT, app_poll, frames_page
from tests.integration.test_wall_page import paired, wall
from tests.scenarios.harness import Scenario
from themi import clock
from themi.web import HealthSources, create_app
from themi.web.kit import SiteContext
from themi_home.wall_app import APK, app_file, older
from themi_home.web.wall_app_pages import connect_link

__all__ = ["wall"]  # the fixture

REPO = Path(__file__).parents[2]
PATHS = ("/app", "/app/themi.apk", "/app/latest.json")


@pytest.fixture
def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An image with the app in it, version 1.24.0."""
    apk = tmp_path / "themi.apk"
    apk.write_bytes(b"PK the app")
    (tmp_path / "themi.apk.version").write_text("1.24.0\n")
    monkeypatch.setenv("THEMI_APP_FILE", str(apk))
    return apk


async def test_a_frame_gets_the_app_with_no_sign_in(wall: Scenario, built: Path) -> None:
    async with web_client(wall) as frame:
        page = await frame.get("/app")
        assert page.status_code == 200 and "Download version 1.24.0" in page.text
        file = await frame.get("/app/themi.apk")
        assert file.content == b"PK the app"
        assert file.headers["content-type"] == APK
        assert "themi-1.24.0.apk" in file.headers["content-disposition"]
        assert (await frame.get("/app/latest.json")).json() == {"version": "1.24.0"}


def test_connect_this_device_opens_the_app_with_the_address() -> None:
    opens = "#Intent;scheme=themi;package=io.github.madicen.themi;end"
    assert connect_link("https://themi.example.com") == f"intent://connect/themi.example.com{opens}"
    assert connect_link("https://a.example:8443/") == f"intent://connect/a.example:8443{opens}"
    for address in ("http://themi.example.com", "", "https://", "https://a.example/themi"):
        assert connect_link(address) is None


async def test_the_app_page_offers_it_only_where_the_app_can_connect(
    wall: Scenario, built: Path
) -> None:
    for address, offered in (("https://themi.example.com", True), ("http://localhost", False)):
        web = create_app(
            HealthSources(wall.app.db, None, clock.now()),
            SiteContext(wall.app, base_url=address, secure_cookies=False),
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=web), base_url=address
        ) as frame:
            page = (await frame.get("/app")).text
        assert ("intent://connect/themi.example.com#" in page) is offered
        assert address in page


async def test_an_image_without_the_app_has_no_page_for_it(
    wall: Scenario, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for named in ("", str(tmp_path / "themi.apk")):
        monkeypatch.setenv("THEMI_APP_FILE", named)
        async with web_client(wall) as frame:
            assert [(await frame.get(path)).status_code for path in PATHS] == [404] * 3
        assert 'href="/app"' not in await frames_page(wall)


@pytest.mark.parametrize("version", ["", "latest", "1.2", "1.2.3-rc1"])
def test_a_file_with_no_proper_version_is_not_offered(built: Path, version: str) -> None:
    built.with_name("themi.apk.version").write_text(version)
    assert app_file() is None


async def test_wall_frames_says_when_an_update_is_ready(wall: Scenario, built: Path) -> None:
    async with web_client(wall) as frame:
        await paired(wall, frame)
        await app_poll(frame, f"{AGENT} ThemiApp/1.23.9")
        assert "An update is ready (version 1.24.0)" in await frames_page(wall)
        await app_poll(frame, f"{AGENT} ThemiApp/1.24.0")
        assert "An update is ready" not in await frames_page(wall)


@pytest.mark.parametrize(
    ("here", "there", "is_older"),
    [
        ("1.9.9", "1.10.0", True),
        ("1.10.0", "1.9.9", False),
        ("1.2.3", "1.2.3", False),
        (None, "1.2.3", False),
        ("odd", "1.2.3", False),
    ],
)
def test_older_goes_by_the_numbers(here: str | None, there: str, is_older: bool) -> None:
    assert older(here, there) is is_older


def test_the_apps_version_is_the_release_that_last_changed_it(tmp_path: Path) -> None:
    """tools/app_version.sh: a frame isn't told of an update when only Themi changed."""

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
            cwd=tmp_path, check=True, capture_output=True,
        )  # fmt: skip

    def release(version: str, **files: str) -> str:
        for name, text in files.items():
            path = tmp_path / ("android/app.kt" if name == "app" else "themi.py")
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
        git("add", ".")
        git("commit", "-m", version)
        git("tag", f"v{version}")
        script = REPO / "tools" / "app_version.sh"
        return subprocess.run(
            [str(script), version], cwd=tmp_path, check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init")
    assert release("1.0.0", themi="one") == "1.0.0"
    assert release("1.9.0", app="one") == "1.9.0"
    assert release("1.10.0", themi="two") == "1.9.0"
    assert release("1.11.0", themi="three") == "1.9.0"
    assert release("1.12.0", app="two") == "1.12.0"
    assert release("1.12.1", themi="four") == "1.12.0"
