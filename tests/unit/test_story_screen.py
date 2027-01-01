"""SY2: how a story looks (`static/stories.css`): its colours are its own, the same by day and by
night, and keep their contrast; and every story has its picture."""

from __future__ import annotations

import re
from pathlib import Path

from tests.unit.test_wall_look import contrast
from themi_home.story_book import BUILT_IN

WEB = Path(__file__).parents[2] / "src/themi_home/web"
CSS = (WEB / "static/stories.css").read_text()


def test_its_words_keep_their_contrast() -> None:
    t = dict(re.findall(r"(--story-[\w-]+): (#\w{6})", CSS))
    for fg, bg in (("fg", "bg"), ("soft", "bg"), ("fg", "button")):
        assert contrast(t[f"--story-{fg}"], t[f"--story-{bg}"]) >= 4.5


def test_the_mornings_button_keeps_its_contrast() -> None:
    css = (WEB / "static/new-year.css").read_text()
    t = dict(re.findall(r"(--[\w-]+): (#\w{6})", css[css.index(".ny-morning {") :]))
    assert contrast(t["--on-ny-dawn"], t["--ny-b3"]) >= 4.5


def test_every_story_has_its_picture() -> None:
    art = (WEB / "templates/_story_art.html").read_text()
    drawn = re.findall(r'name == "(\w+)"', art)
    assert set(drawn) == {*(s.key for s in BUILT_IN), "sea", "tree"}  # and hills, the rest
    assert "<animate" not in art
