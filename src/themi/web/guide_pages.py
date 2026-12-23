"""Guides (F29ha): the family's own guides, to add, read and delete. Each person sees the
household's and their own.

WS18: the guides down the side and the open one beside it. A chart (rows of cells, as a
picture is copied: "Quinoa | 1 : 1.5 | 3 min") is drawn as a table; the lines that were hard
to read in the picture are marked, and named under it. Ask Themi about it, Edit, and find."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.core import keys
from themi.core.tools import ToolFailed
from themi.standard.guide_pictures import hard_to_read
from themi.standard.guides import Guide, Guides
from themi.web.kit import Kit

SIDE_LINE = 48  # characters of a guide's first line under its name, down the side
RULE = re.compile(r"^[\s|:+-]+$")  # a "---|---" line between a table's head and its rows


@dataclass(frozen=True)
class Block:
    """A piece of a guide as drawn: a run of lines, or a table (its first row the head).
    `hard`: which lines (or rows) were hard to read, by their place in the block."""

    lines: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    hard: set[int] = field(default_factory=set)

    @property
    def table(self) -> bool:
        return bool(self.rows)


def _cells(line: str) -> list[str] | None:
    """A line's cells when it's a row of a chart ("a | b | c", or tab-separated)."""
    sep = "|" if "|" in line else "\t" if "\t" in line else None
    if sep is None:
        return None
    cells = [" ".join(c.split()) for c in line.strip().strip("|").split(sep)]
    return cells if len(cells) >= 2 else None


def blocks(guide: Guide) -> list[Block]:
    """The guide as drawn: runs of two or more rows with the same number of cells become a
    table; everything else stays lines."""
    unclear = set(guide.unclear)
    lines = [" ".join(line.split()) for line in guide.text.splitlines()]
    lines = [line for line in lines if line]
    found: list[Block] = []
    n = 0
    while n < len(lines):
        cells = _cells(lines[n])
        rows: list[list[str]] = []
        hard: set[int] = set()
        m = n
        while m < len(lines):
            if RULE.match(lines[m]) and rows:
                m += 1
                continue
            row = _cells(lines[m])
            if row is None or cells is None or len(row) != len(cells):
                break
            if lines[m] in unclear:
                hard.add(len(rows))
            rows.append(row)
            m += 1
        if len(rows) >= 2:
            found.append(Block(rows=rows, hard=hard))
            n = m
            continue
        if found and not found[-1].table:
            last = found[-1]
        else:
            last = Block()
            found.append(last)
        if lines[n] in unclear:
            last.hard.add(len(last.lines))
        last.lines.append(lines[n])
        n += 1
    return found


def side_line(guide: Guide, originals: list[tuple[int, str]]) -> str:
    """Under a guide's name down the side: whose it is, where it came from, how it starts."""
    parts = []
    if guide.personal:
        parts.append("Just yours")
    if originals:
        pdf = any(mime == "application/pdf" for _, mime in originals)
        parts.append("From your PDF" if pdf else "From your picture")
    first = guide.text.strip().splitlines()[0] if guide.text.strip() else ""
    first = " ".join(first.replace("|", " ").split())
    if first and first != guide.name:
        parts.append(first if len(first) <= SIDE_LINE else first[: SIDE_LINE - 1] + "…")
    return " · ".join(parts)


def ask_words(guide: Guide) -> str:
    """What Ask Themi about it starts the chat box with."""
    return f"About the “{guide.name}” guide: "


def ask_href(guide: Guide) -> str:
    """The website's chat, with the box started on a question about this guide."""
    return "/chat?say=" + quote(ask_words(guide)) + "#say"


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def guides() -> Guides:
        assert app.services.maybe(keys.guides) is not None
        return app.services.maybe(keys.guides)

    @router.get("/guides", response_class=HTMLResponse)
    def guides_page(request: Request) -> HTMLResponse:
        session = kit.current(request)
        shown = guides().visible(session.member)
        originals = {g.id: guides().originals(g.id) for g in shown}  # F29hb
        wanted = request.query_params.get("open", "")
        opened = next((g for g in shown if str(g.id) == wanted), shown[0] if shown else None)
        return kit.with_flash(
            request,
            "guides.html",
            session,
            guides=shown,
            originals=originals,
            sides={g.id: side_line(g, originals[g.id]) for g in shown},
            opened=opened,
            chosen=bool(wanted) and opened is not None,  # on a phone, the open one alone
            blocks=blocks(opened) if opened else [],
            notes=guides().notes(opened) if opened else [],  # GW1: sources of gram weights
            hard=hard_to_read(opened.unclear) if opened and opened.unclear else "",
            # the website's chat when it's on; otherwise, what to ask in their own chat
            ask=ask_href(opened) if opened and "web_chat" in app.channel.channels else "",
            editing=request.query_params.get("edit") == "1",
        )

    @router.get("/guides/{guide_id:int}/original/{n:int}")
    def guide_original(request: Request, guide_id: int, n: int) -> Response:
        """F29hb: the photo or PDF a guide was read from, decrypted only for this answer."""
        session = kit.current(request)
        found = guides().original(session.member, guide_id, n)
        if found is None:
            return Response(status_code=404)
        mime_type, data = found
        return Response(
            data,
            media_type=mime_type,
            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
        )

    @router.post("/guides")
    async def add_guide(request: Request) -> Response:
        session, form = await kit.checked(request)
        try:
            guide = guides().save(
                session.member,
                str(form.get("name", "")),
                str(form.get("text", "")),
                personal=form.get("personal") == "on",
            )
        except ToolFailed as exc:
            return kit.redirect("/guides", str(exc))
        return kit.redirect(f"/guides?open={guide.id}", f'Saved "{guide.name}".')

    @router.post("/guides/{guide_id:int}/edit")
    async def edit_guide(request: Request, guide_id: int) -> Response:
        """WS18: a guide renamed or its text changed."""
        session, form = await kit.checked(request)
        back = f"/guides?open={guide_id}"
        try:
            guide = guides().edit(
                session.member, guide_id, str(form.get("name", "")), str(form.get("text", ""))
            )
        except ToolFailed as exc:
            return kit.redirect(back + "&edit=1", str(exc))
        if guide is None:
            return kit.redirect("/guides", "That guide isn't one you can change.")
        return kit.redirect(back, f'Saved "{guide.name}".')

    @router.post("/guides/{guide_id:int}/delete")
    async def delete_guide(request: Request, guide_id: int) -> Response:
        session, _ = await kit.checked(request)
        if not guides().delete(session.member, guide_id):
            return kit.redirect("/guides", "That guide isn't one you can delete.")
        return kit.redirect("/guides", "Deleted.")

    return router
