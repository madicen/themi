"""Find, show and file the build prompts (AR4).

docs/BUILD_PROMPTS.md has the prompts still to do, by track. A finished prompt (its status
`[x]`, split, or moved into another) goes to its track's file in docs/prompts/, with its line
of the Progress table, ids and Notes as they were.

Usage: python tools/prompts.py next [TRACK]   the first that can be taken (TRACK: CR, AR...)
       python tools/prompts.py show ID        one prompt, wherever it is
       python tools/prompts.py file           move the finished ones to their track's file
       python tools/prompts.py check          fail when an id is missing or twice, or a
                                              finished prompt wasn't moved (make lint)
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OPEN = "docs/BUILD_PROMPTS.md"
DONE = "docs/prompts"

ID = r"(?:[A-Z][A-Za-z]*)?\d+[a-z0-9]*"
PROMPT = re.compile(rf"### ({ID}) · (.*)")
ROW = re.compile(rf"\| ({ID}) \| (.*) \| (.*) \| (.*) \|\s*")
TABLE = ["| # | Prompt | Milestone | Status |", "| --- | --- | --- | --- |"]
TRACKS = ["| Track | Ids |", "| --- | --- |"]
# Headings of the open file that aren't tracks.
NOT_TRACKS = ("Progress", "Tracks", "Fixed technical choices")
SKIPPED = "CR"  # "implement the next prompt" leaves the core refactor to its own command


class PromptsError(Exception):
    pass


@dataclass
class Prompt:
    id: str
    title: str
    lines: list[str]  # its heading and everything under it
    file: str = ""
    line: int = 0

    @property
    def status(self) -> str:
        for line in self.lines:
            if line.startswith("Status:"):
                return line.removeprefix("Status:").strip()
        early = re.search(r"\((split into .*)\)$", self.title)  # how the first ones said it
        return early[1] if early else ""

    @property
    def finished(self) -> bool:
        return self.status.startswith(("[x]", "split", "moved into"))

    @property
    def can_start(self) -> bool:
        """Open, and not waiting for someone or something."""
        return self.status.startswith(("[ ]", "[~]")) and not re.search(
            r"\b(waiting|blocked|deferred|parked)\b", self.status
        )

    @property
    def depends(self) -> list[str]:
        for i, line in enumerate(self.lines):
            if line.startswith("Depends on:"):
                text = line.removeprefix("Depends on:")
                for more in self.lines[i + 1 :]:  # it may go on to the next line
                    if not more.startswith(" ") and not text.rstrip().endswith(","):
                        break
                    text += " " + more
                return re.findall(rf"\b{ID}\b", re.sub(r"\([^)]*\)", "", text))
        return []


@dataclass
class Track:
    """A `##` heading: what it says first, then its prompts. A `###` that isn't a prompt
    ("Round two") heads the prompts after it."""

    title: str
    intro: list[str] = field(default_factory=list)
    parts: list[Prompt | list[str]] = field(default_factory=list)

    @property
    def prompts(self) -> list[Prompt]:
        return [p for p in self.parts if isinstance(p, Prompt)]

    @property
    def filename(self) -> str:
        name = self.title.split(" (")[0].lower()
        return f"{DONE}/{re.sub('[^a-z0-9]+', '-', name).strip('-')}.md"


@dataclass
class Document:
    head: list[str]  # before the first track; in the open file, the tables and choices too
    rows: list[tuple[str, str]]  # the Progress table: id -> its line
    tracks: list[Track]


def read(text: str, file: str) -> Document:
    head: list[str] = []
    rows: list[tuple[str, str]] = []
    tracks: list[Track] = []
    into = head
    fenced = False
    for number, line in enumerate(text.split("\n"), start=1):
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            title = line[3:].strip()
            if title in NOT_TRACKS:
                into = head
            else:
                tracks.append(Track(title))
                into = tracks[-1].intro
                continue
        elif not fenced and line.startswith("### ") and tracks and into is not head:
            if found := PROMPT.match(line):
                prompt = Prompt(found[1], found[2], [], file, number)
                tracks[-1].parts.append(prompt)
                into = prompt.lines
            else:
                into = []
                tracks[-1].parts.append(into)
        if into is head and (row := ROW.fullmatch(line)):
            rows.append((row[1], line))
            continue
        into.append(line)
    return Document(head, rows, tracks)


def _ends(lines: list[str]) -> list[str]:
    """Without the blank lines and rules around it."""
    first, last = 0, len(lines)
    while last > first and lines[last - 1].strip() in ("", "---"):
        last -= 1
    while first < last and not lines[first].strip():
        first += 1
    return lines[first:last]


def _body(tracks: list[Track], *, headed: bool) -> list[str]:
    out: list[str] = []
    for track in tracks:
        blocks = [track.intro, *(p.lines if isinstance(p, Prompt) else p for p in track.parts)]
        if headed:
            out += [f"## {track.title}", ""]
        for block in blocks:
            if kept := _ends(block):
                out += [*kept, ""]
    return out


def write_done(track: Track, rows: list[tuple[str, str]]) -> str:
    """A track's file of finished prompts."""
    more = "The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md)."
    head = [f"# {track.title}: finished prompts", "", more, ""]
    table = [*TABLE, *(line for _, line in rows), ""] if rows else []
    return "\n".join([*head, *table, *_body([track], headed=False)])


def read_done(text: str, file: str) -> tuple[Track, list[tuple[str, str]]]:
    """`write_done` the other way."""
    lines = text.split("\n")
    title = lines[0].removeprefix("# ").removesuffix(": finished prompts")
    rest = [f"## {title}", *lines[3:]]  # the same length up to there: lines count right
    document = read("\n".join(rest), file)
    (track,) = document.tracks
    rows = [(m[1], line) for line in track.intro if (m := ROW.fullmatch(line))]
    track.intro = [x for x in track.intro if x not in TABLE and not ROW.fullmatch(x)]
    for prompt in track.prompts:
        prompt.line += 2
    return track, rows


class Book:
    """Every prompt, in the open file and the finished ones."""

    def __init__(self, root: Path = REPO_ROOT) -> None:
        self.root = root
        self.open = read((root / OPEN).read_text(), OPEN)
        self.done: dict[str, tuple[Track, list[tuple[str, str]]]] = {}
        for path in sorted((root / DONE).glob("*.md")):
            name = f"{DONE}/{path.name}"
            self.done[name] = read_done(path.read_text(), name)

    def prompts(self) -> list[Prompt]:
        done = [p for track, _ in self.done.values() for p in track.prompts]
        return [p for track in self.open.tracks for p in track.prompts] + done

    def find(self, name: str) -> Prompt:
        for prompt in self.prompts():
            if prompt.id.lower() == name.lower():
                return prompt
        raise PromptsError(f"There's no prompt {name}.")

    def file_finished(self) -> list[str]:
        """Move each finished prompt to its track's file. Returns their ids."""
        moved: list[str] = []
        rows = dict(self.open.rows)
        for track in self.open.tracks:
            going = [p for p in track.prompts if p.finished]
            if not going:
                continue
            moved += [p.id for p in going]
            filed, filed_rows = self.done.setdefault(track.filename, (Track(track.title), []))
            stays = {id(part) for part in track.parts if self._stays(track, part)}
            filed.parts += [p for p in track.parts if id(p) not in stays]
            track.parts = [p for p in track.parts if id(p) in stays]
            if not track.parts:  # the track is finished: what it says goes too
                filed.intro = track.intro + filed.intro
            ids = {p.id for p in going}
            for name in list(rows):
                if name in ids or (name not in self._ids() and _parent(name) in ids):
                    filed_rows.append((name, rows.pop(name)))
        self.open.tracks = [t for t in self.open.tracks if t.parts]
        self.open.rows = [(name, line) for name, line in self.open.rows if name in rows]
        return moved

    def _ids(self) -> set[str]:
        return {p.id for p in self.prompts()}

    def _stays(self, track: Track, part: Prompt | list[str]) -> bool:
        if isinstance(part, Prompt):
            return not part.finished
        after = track.parts[next(i for i, p in enumerate(track.parts) if p is part) + 1 :]
        for other in after:  # a heading stays while a prompt under it does
            if not isinstance(other, Prompt):
                return False
            if not other.finished:
                return True
        return False

    def save(self) -> None:
        (self.root / DONE).mkdir(parents=True, exist_ok=True)
        for name, (track, rows) in self.done.items():
            (self.root / name).write_text(write_done(track, rows))
        head: list[str] = []
        for line in self.open.head:
            if line.startswith("| ["):  # the list of tracks, made again
                continue
            head.append(line)
            if line == TABLE[1]:
                head += [row for _, row in self.open.rows]
            elif line == TRACKS[1]:
                head += self._tracks()
        text = "\n".join([*_ends(head), "", *_body(self.open.tracks, headed=True)])
        (self.root / OPEN).write_text(text)

    def _tracks(self) -> list[str]:
        lines = []
        for name, (track, _) in sorted(self.done.items()):
            letters = dict.fromkeys(re.sub(r"\d.*", "", p.id) for p in track.prompts)
            ids = ", ".join(x for x in letters if x) or "numbers"
            lines.append(f"| [{track.title}]({name.removeprefix('docs/')}) | {ids} |")
        return lines

    # ----- the commands ---------------------------------------------------------

    def next(self, prefix: str = "") -> str:
        """The first prompt that can be taken, with what it depends on."""
        waiting: list[str] = []
        for track in self.open.tracks:
            for prompt in track.prompts:
                letters = re.sub(r"\d.*", "", prompt.id)
                if prefix.upper() != letters and (prefix or letters == SKIPPED):
                    continue
                if prompt.finished:
                    continue
                needs = self._needs(prompt)
                if prompt.can_start and all(done for _, done in needs):
                    states = ", ".join(name for name, _ in needs) or "nothing"
                    lines = [
                        f"{prompt.id} · {prompt.title}",
                        f"Status: {prompt.status}. Depends on: {states} (done).",
                        f"{prompt.file}:{prompt.line}",
                    ]
                    if waiting:
                        lines += ["", "Passed over:", *waiting]
                    return "\n".join(lines)
                missing = [name for name, done in needs if not done]
                why = f"needs {', '.join(missing)}" if missing else prompt.status
                waiting.append(f"- {prompt.id} · {prompt.title}: {why}")
        return "\n".join(["Nothing can be taken now.", *waiting])

    def _needs(self, prompt: Prompt) -> list[tuple[str, bool]]:
        known = {p.id: p for p in self.prompts()}
        return [(d, known[d].finished) for d in prompt.depends if d in known and d != prompt.id]

    def problems(self) -> list[str]:
        found: list[str] = []
        where: dict[str, list[str]] = {}
        for prompt in self.prompts():
            where.setdefault(prompt.id, []).append(f"{prompt.file}:{prompt.line}")
            if not prompt.status:
                found.append(f"{prompt.id} has no Status line ({prompt.file}:{prompt.line})")
        for name, places in where.items():
            if len(places) > 1:
                found.append(f"{name} is there {len(places)} times: {', '.join(places)}")
        files = [(OPEN, self.open.rows), *((f, rows) for f, (_, rows) in self.done.items())]
        listed: dict[str, str] = {}
        for file, rows in files:
            for name, _ in rows:
                if name in listed:
                    found.append(f"{name} is in two Progress lines ({listed[name]} and {file})")
                listed[name] = file
        by_id = {p.id: p for p in self.prompts()}
        for name, file in listed.items():
            prompt = by_id.get(name)
            if prompt is None:  # one half of a split can be told in the other's prompt
                parent = by_id.get(_parent(name))
                if parent is None or not parent.status.startswith("split"):
                    found.append(f"{name} has a Progress line ({file}) and no prompt")
            elif prompt.file != file:
                found.append(f"{name}'s Progress line is in {file}; the prompt is in {prompt.file}")
        for prompt in by_id.values():
            parts = any(_parent(name) == prompt.id for name in listed)  # C2: C2a, C2b...
            if prompt.id not in listed and not parts:
                found.append(f"{prompt.id} has no Progress line")
            if prompt.file == OPEN and prompt.finished:
                found.append(
                    f"{prompt.id} is finished: move it with `python tools/prompts.py file`"
                )
            if prompt.file != OPEN and not prompt.finished:
                found.append(f"{prompt.id} isn't finished, and is in {prompt.file}")
        return found


def _parent(name: str) -> str:
    return name[:-1] if name[-1:].isalpha() else name


def main(argv: list[str]) -> int:
    match argv:
        case ["next"]:
            print(Book().next())
        case ["next", prefix]:
            print(Book().next(prefix))
        case ["show", name]:
            try:
                prompt = Book().find(name)
            except PromptsError as exc:
                print(exc)
                return 1
            print(f"{prompt.file}:{prompt.line}\n")
            print("\n".join(_ends(prompt.lines)))
        case ["file"]:
            book = Book()
            moved = book.file_finished()
            if moved:
                book.save()
            print(f"Moved {', '.join(moved)}." if moved else "Nothing to move.")
        case ["check"]:
            problems = Book().problems()
            for problem in problems:
                print(f"build prompts: {problem}")
            return 1 if problems else 0
        case _:
            print(__doc__)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
