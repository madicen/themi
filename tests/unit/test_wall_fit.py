"""F70e (Michael's bug #309): a column's body scrolls and draws every item; while there's more
below, its foot fades. `moreBelow` (wall-fit.js) is run under node; the page is checked in
test_wall_fold_browser.py and the wiring in test_wall_look.py.

F58c's `fitColumn` (cutting items into "+N more" and, F65c, "N done") went with F70e, and its
cases with it: nothing is cut on the page any more."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

FIT = Path(__file__).parents[2] / "src/themi_home/web/static/wall-fit.js"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node isn't installed")


def more_below(scroll_top: float, client: float, scroll: float) -> bool:
    script = (
        f"const f = require({json.dumps(str(FIT))});"
        f"console.log(JSON.stringify(f.moreBelow({scroll_top}, {client}, {scroll})));"
    )
    run = subprocess.run(
        [str(NODE), "-e", script], capture_output=True, text=True, check=True, timeout=20
    )
    return bool(json.loads(run.stdout))


def test_a_column_with_more_below_fades() -> None:
    assert more_below(0, 400, 900)
    assert more_below(480, 400, 900)  # 20 px still to go


def test_at_its_end_or_with_room_to_spare_it_doesnt() -> None:
    assert not more_below(500, 400, 900)
    assert not more_below(497, 400, 900)  # within a few px: the end
    assert not more_below(0, 900, 600)


def test_nothing_on_the_page_cuts_items_any_more() -> None:
    source = FIT.read_text()
    assert "fitColumn" not in source and "wall-cut" not in source
