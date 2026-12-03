"""WL10 (Michael, 2026-12-03): the wall turns with the frame. Each frame's Layout on Wall
frames (follow the screen, always portrait, always landscape) reaches its page as
`data-layout`; a member's own phone never gets one; the installed app no longer locks
portrait; the shape script runs before the stylesheets. The shape itself is picked in the
browser: `test_wall_shape_browser.py`."""

from __future__ import annotations

import re

import httpx

from tests.fixtures.web import sign_in, web_client
from tests.integration.test_wall_screen import frame, wall
from tests.scenarios.harness import Scenario
from themi_home.wall import WallDevices

__all__ = ["wall"]  # the fixture


def html_tag(page: str) -> str:
    found = re.search(r"<html[^>]*>", page)
    assert found is not None
    return found.group(0)


def only_frame(s: Scenario) -> int:
    (device,) = s.app.services.get(WallDevices).all()
    return device.id


async def save(s: Scenario, phone: httpx.AsyncClient, csrf: str, device: int, layout: str) -> str:
    response = await phone.post(
        f"/wall/frames/{device}/layout", data={"csrf": csrf, "layout": layout}
    )
    assert response.status_code in (200, 303)
    return (await phone.get("/wall/frames")).text


async def test_a_frame_follows_the_screen_until_its_layout_is_held(wall: Scenario) -> None:
    async with web_client(wall) as tv, web_client(wall) as phone:
        await frame(wall, tv)
        assert "data-layout" not in html_tag((await tv.get("/wall")).text)
        device = only_frame(wall)
        csrf = await sign_in(wall, phone, "Erin")
        page = await save(wall, phone, csrf, device, "landscape")
        assert "Saved. The frame shows it at its next refresh." in page
        assert re.search(r'<option value="landscape"\s+selected>Always landscape', page)
        assert 'data-layout="landscape"' in html_tag((await tv.get("/wall")).text)
        await save(wall, phone, csrf, device, "portrait")
        assert 'data-layout="portrait"' in html_tag((await tv.get("/wall")).text)
        await save(wall, phone, csrf, device, "")
        assert "data-layout" not in html_tag((await tv.get("/wall")).text)


async def test_an_unknown_layout_changes_nothing(wall: Scenario) -> None:
    async with web_client(wall) as tv, web_client(wall) as phone:
        await frame(wall, tv)
        device = only_frame(wall)
        csrf = await sign_in(wall, phone, "Erin")
        await save(wall, phone, csrf, device, "landscape")
        assert "Nothing changed." in await save(wall, phone, csrf, device, "sideways")
        assert wall.app.services.get(WallDevices).all()[0].layout == "landscape"


async def test_each_frame_keeps_its_own_layout(wall: Scenario) -> None:
    async with web_client(wall) as hall, web_client(wall) as kitchen, web_client(wall) as phone:
        await frame(wall, hall)
        await frame(wall, kitchen)
        first, _ = (d.id for d in wall.app.services.get(WallDevices).all())
        csrf = await sign_in(wall, phone, "Erin")
        await save(wall, phone, csrf, first, "landscape")
        assert 'data-layout="landscape"' in html_tag((await hall.get("/wall")).text)
        assert "data-layout" not in html_tag((await kitchen.get("/wall")).text)


async def test_only_admins_hold_a_layout(wall: Scenario) -> None:
    async with web_client(wall) as tv, web_client(wall) as phone:
        await frame(wall, tv)
        device = only_frame(wall)
        csrf = await sign_in(wall, phone, "Husband")
        response = await phone.post(
            f"/wall/frames/{device}/layout", data={"csrf": csrf, "layout": "landscape"}
        )
        assert response.status_code in (302, 303, 403)
        assert wall.app.services.get(WallDevices).all()[0].layout is None


async def test_a_members_phone_always_follows_its_screen(wall: Scenario) -> None:
    async with web_client(wall) as tv, web_client(wall) as phone:
        await frame(wall, tv)
        wall.app.services.get(WallDevices).set_layout(only_frame(wall), "landscape")
        await sign_in(wall, phone, "Erin")
        assert "data-layout" not in html_tag((await phone.get("/wall")).text)


async def test_the_shape_script_runs_before_the_stylesheets(wall: Scenario) -> None:
    async with web_client(wall) as tv:
        await frame(wall, tv)
        page = (await tv.get("/wall")).text
    head = page[: page.index("</head>")]
    shape = re.search(r'<script src="[^"]*wall-shape\.js[^"]*"></script>', head)
    assert shape is not None, "not deferred, in the head"
    assert shape.start() < head.index('rel="stylesheet"')
