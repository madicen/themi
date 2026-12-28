"""KB15: a baby's day and week in a real headless Chrome: on the wall, a phone and the
website, light and dark, nothing cut off. Skipped without Chrome."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from tests.integration.test_session_page_browser import CHROME, page_in_chrome, until
from tests.integration.test_wall_baby_card_browser import FONTS
from tests.integration.test_wall_screen import wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import allie_as_a_baby, baby_logs
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

# Words that run into each other or out of the page, and a day too small to tap.
MISFITS = """(function () {
  var week = document.querySelector('.baby-week'), box = week.getBoundingClientRect(), bad = [];
  week.querySelectorAll('td, th, p, summary, .bd-milk, .bd-name').forEach(function (e) {
    if (e.getBoundingClientRect().right > box.right + 1 || e.scrollWidth > e.clientWidth + 1)
      bad.push(e.textContent.trim());
  });
  week.querySelectorAll('.bd-row, summary').forEach(function (e) {
    if (e.getBoundingClientRect().height < 43.9) bad.push('small ' + e.textContent.trim());
  });
  week.querySelectorAll('.bd-axis svg, .bd-hours').forEach(function (svg) {
    ['.bd-hour', '.bd-size'].forEach(function (kind) {
      var last = null;
      svg.querySelectorAll(kind).forEach(function (t) {
        var r = t.getBoundingClientRect();
        if (r.width && last && r.left < last) bad.push('over ' + t.textContent);
        if (r.width) last = r.right;
      });
    });
  });
  return bad.join('; ');
})()"""


def a_few_days(s: Scenario) -> int:
    allie, logs, now = allie_as_a_baby(s), baby_logs(s), clock.now()
    for hours in range(0, 24 * 8, 3):  # a feed every three hours, and sleep between them
        at = now - timedelta(hours=hours, minutes=5)
        logs.log(allie.id, "feed", {"amount": "4.5oz"}, at=at)
        logs.log(allie.id, "diaper", {"diaper": "both"}, at=at + timedelta(minutes=2))
        if hours:
            logs.log(allie.id, "sleep", at=at + timedelta(minutes=30))
            logs.log(allie.id, "wake", at=at + timedelta(hours=2, minutes=40))
    logs.log(allie.id, "dose", {"medicine": "Vitamin D"}, at=now - timedelta(hours=1))
    logs.log(allie.id, "growth", {"weight": "14 lb 2 oz"}, at=now - timedelta(days=9))
    return allie.id


@pytest.mark.parametrize("font", FONTS)
@pytest.mark.parametrize(
    "width, height, page",
    [(1080, 1920, "wall"), (1920, 1080, "wall"), (360, 740, "wall"), (360, 740, "site")],
)
async def test_kb15_the_day_and_week_fit(
    wall: Scenario, width: int, height: int, page: str, font: str
) -> None:
    clock.resume()
    child = a_few_days(wall)
    erin = wall.member("Erin")
    async with page_in_chrome(wall, erin, "body", width=width, height=height) as tab:
        where = "/wall" if page == "wall" else f"/children/baby?child={child}"
        await tab.value(f"window.location.href = {json.dumps(where)}; true")
        if page == "wall":
            ready = "!!window.htmx && !!document.querySelector('#wall-view')"
            assert await until(lambda: tab.value(ready))
            await tab.value(
                f"htmx.ajax('GET', '/wall/view/baby/{child}',"
                " {target: '#wall-view', swap: 'innerHTML'}); true"
            )
        styled = (  # drawn, and its stylesheet's there
            "(e => !!e && getComputedStyle(e).display === 'flex')"
            "(document.querySelector('.baby-week'))"
        )
        assert await until(lambda: tab.value(styled))
        await tab.value(f"document.body.style.fontFamily = {json.dumps(font)}; true")
        assert await tab.value(MISFITS) == ""
        ink = "getComputedStyle(document.querySelector('.bd-sleep')).fill"
        light = await tab.value(ink)
        assert light != "rgb(0, 0, 0)"
        if page == "site":  # dark has colours of its own
            await tab.call(
                "Emulation.setEmulatedMedia",
                features=[{"name": "prefers-color-scheme", "value": "dark"}],
            )
            assert await tab.value(ink) != light
