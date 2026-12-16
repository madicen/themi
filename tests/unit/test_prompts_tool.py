"""AR4: tools/prompts.py finds, shows and files the build prompts."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools import prompts

OPEN = """# Themi build prompts

How it works.

## Progress

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| A1 | Lamps: on | Lamps | [x] 2026-12-01 |
| A2a | Lamps: off | Lamps | [x] 2026-12-02 |
| A2b | Lamps: dim | Lamps | [ ] |
| B1 | Kettle: boil | Kettle | [x] 2026-12-03 |
| CR1 | Core: one | Core | [ ] |
| C1 | Cat: feed | Cat | [ ] waiting (Erin) |
| C2 | Cat: brush | Cat | [ ] |
| C3 | Cat: play | Cat | [ ] |

## Tracks

| Track | Ids |
| --- | --- |

## Fixed technical choices

- Python.

## Core

### CR1 · Core: one
Status: [ ]
Depends on: none

## Lamps

What lamps are for.

### A1 · Lamps: on
Status: [x] 2026-12-01
Depends on: none
Notes:
- It turns on.

```
### A9 · not a prompt, an example
```

### A2 · Lamps: off and dim
Status: split into A2a and A2b

### A2a · Lamps: off
Status: [x] 2026-12-02
Depends on: A1

### A2b · Lamps: dim
Status: [ ]
Depends on: C2

---

## Kettle

What the kettle is for.

### Round one

Only tea.

### B1 · Kettle: boil
Status: [x] 2026-12-03
Depends on: none

## Cat

### C1 · Cat: feed
Status: [ ] waiting (Erin)
Depends on: none

### C2 · Cat: brush
Status: [ ]
Depends on: B1 (the kettle), A2a,
  A1
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "BUILD_PROMPTS.md").write_text(
        OPEN + "\n### C3 · Cat: play\nStatus: [ ]\nDepends on: C2\n"
    )
    return tmp_path


def filed(root: Path) -> Path:
    book = prompts.Book(root)
    book.file_finished()
    book.save()
    return root


def test_filing_moves_each_finished_prompt_whole(root: Path) -> None:
    assert prompts.Book(root).file_finished() == ["A1", "A2", "A2a", "B1"]
    filed(root)
    lamps = (root / "docs/prompts/lamps.md").read_text()
    assert lamps.startswith("# Lamps: finished prompts\n")
    assert "| A1 | Lamps: on | Lamps | [x] 2026-12-01 |" in lamps
    assert "- It turns on.\n\n```\n### A9 · not a prompt, an example\n```" in lamps
    left = (root / "docs/BUILD_PROMPTS.md").read_text()
    assert "Lamps: on" not in left and "What lamps are for." in left  # A2b is still to do
    assert "| A2b | Lamps: dim | Lamps | [ ] |" in left
    assert "| [Lamps](prompts/lamps.md) | A |" in left
    assert left.index("- Python.") < left.index("## Core")


def test_a_finished_tracks_words_go_with_it(root: Path) -> None:
    filed(root)
    left = (root / "docs/BUILD_PROMPTS.md").read_text()
    assert "## Kettle" not in left and "Only tea." not in left
    kettle = (root / "docs/prompts/kettle.md").read_text()
    assert "What the kettle is for." in kettle and "### Round one\n\nOnly tea." in kettle


def test_after_filing_every_prompt_is_there_once_and_filing_again_changes_nothing(
    root: Path,
) -> None:
    before = {p.id for p in prompts.Book(root).prompts()}
    filed(root)
    book = prompts.Book(root)
    assert {p.id for p in book.prompts()} == before and book.problems() == []
    texts = {p: p.read_text() for p in (root / "docs").rglob("*.md")}
    filed(root)
    assert {p: p.read_text() for p in (root / "docs").rglob("*.md")} == texts


def test_a_prompt_finished_later_joins_its_track(root: Path) -> None:
    filed(root)
    path = root / "docs/BUILD_PROMPTS.md"
    text = path.read_text().replace("| Lamps | [ ] |", "| Lamps | [x] |")
    path.write_text(text.replace("Status: [ ]\nDepends on: C2\n\n## Cat", "Status: [x]\n\n## Cat"))
    assert prompts.Book(root).file_finished() == ["A2b"]
    filed(root)
    lamps = (root / "docs/prompts/lamps.md").read_text()
    assert lamps.index("### A2a") < lamps.index("### A2b")
    assert "What lamps are for." in lamps  # nothing left, so its words came too
    assert prompts.Book(root).problems() == []


@pytest.mark.parametrize("done_first", [False, True])
def test_where_a_prompt_is(root: Path, done_first: bool) -> None:
    if done_first:
        filed(root)
    for name in ("A1", "A2b"):
        prompt = prompts.Book(root).find(name.lower())
        line = (root / prompt.file).read_text().split("\n")[prompt.line - 1]
        assert line.startswith(f"### {name} · ")
    with pytest.raises(prompts.PromptsError, match="no prompt Z9"):
        prompts.Book(root).find("Z9")


def test_next_is_the_first_that_can_be_taken(root: Path) -> None:
    found = prompts.Book(filed(root)).next()
    assert found.startswith("C2 · Cat: brush\nStatus: [ ]. Depends on: B1, A2a, A1 (done).")
    assert "- A2b · Lamps: dim: needs C2" in found
    assert "- C1 · Cat: feed: [ ] waiting (Erin)" in found
    assert "CR1" not in found
    assert prompts.Book(root).next("CR").startswith("CR1 · Core: one")
    assert prompts.Book(root).next("A").startswith("Nothing can be taken now.")


def test_the_check_says_whats_wrong(root: Path) -> None:
    path = filed(root) / "docs/BUILD_PROMPTS.md"
    good = path.read_text()
    path.write_text(good + "\n### A1 · Lamps: again\nStatus: [ ]\n\n### D1 · New\nDepends on: A1\n")
    found = "\n".join(prompts.Book(root).problems())
    assert "A1 is there 2 times" in found
    assert "D1 has no Status line" in found and "D1 has no Progress line" in found
    path.write_text(good.replace("### C1 ·", "### Cat food"))
    assert "C1 has a Progress line (docs/BUILD_PROMPTS.md) and no prompt" in "\n".join(
        prompts.Book(root).problems()
    )
    path.write_text(good.replace("Status: [ ] waiting (Erin)", "Status: [x] 2026-12-09"))
    assert any("C1 is finished: move it" in p for p in prompts.Book(root).problems())


def test_todays_prompts_are_in_order() -> None:
    book = prompts.Book()
    assert book.problems() == []
    assert len(book.prompts()) > 800  # all of them are found, the numbered ones too
    assert book.find("01").finished and book.find("SP7b").finished
