"""Spending (X1): the household's takeout and eating out, and your own business expenses,
a month at a time, with your business expenses as a CSV to download.

Expense sheets (EX1b): a sheet at a time (a picker of books, then their tabs), each value
with its status in words and a small mark, where it came from as a link, a tick to check
an entry, and a field editor for the sheet's owner.

Business expenses, and any sheet of someone's own, are only ever their own: no route shows
a sheet its owner isn't the one signed in.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import InvalidValue
from themi.core.tools import ToolFailed
from themi.web.kit import Kit, Undo
from themi_home import expense_export as export
from themi_home import keys
from themi_home.expense_sheets import ExpenseSheets, parse_value, show
from themi_home.expenses import (
    FIELD_TYPES,
    SOURCE_WORDS,
    STATUS_MARKS,
    STATUS_WORDS,
    FieldDef,
    Sheet,
    Value,
    field_key,
)
from themi_home.spending import KIND_WORDS, Spend, Spending, SpendingSettings, money, month_of


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def spending() -> Spending:
        assert app.services.maybe(keys.spending) is not None
        return app.services.maybe(keys.spending)

    def sheets() -> ExpenseSheets:
        found = app.services.maybe(keys.expense_sheets)
        assert found is not None
        return found

    def month(request: Request) -> date:
        try:
            return month_of(request.query_params.get("month", ""), spending().today())
        except ToolFailed:
            return spending().today().replace(day=1)

    def books(member: Any) -> list[dict[str, Any]]:
        expenses = sheets().expenses
        return [
            {"book": b, "tabs": expenses.sheets(b.id)}
            for b in expenses.books(member)
            if expenses.sheets(b.id)
        ]

    @router.get("/spending", response_class=HTMLResponse)
    def spending_page(request: Request) -> HTMLResponse:
        session = kit.current(request)
        member = session.member
        first = month(request)
        spends = spending().month(first, business_of=member)
        previous = (first.replace(day=1) - date.resolution).replace(day=1)
        following = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
        show = request.query_params.get("show", "all")
        show = show if show in FILTERS else "all"
        takeout = [s for s in spends if s.kind == "takeout" and not s.business]
        budget = app.store.household(SpendingSettings).takeout_budget_cents
        spent = sum(s.amount_cents for s in takeout)
        rows = [
            {
                "id": s.id,
                "on": s.spent_on,
                "place": s.place or "somewhere",
                "amount": money(s.amount_cents),
                "kind": KIND_WORDS[s.kind],
                "business": s.business,
                "who": app.store.get_member(s.member_id).name,
                "mine": s.member_id == member.id,
                "receipt": s.email_id is not None,
            }
            for s in spends
            if shown(s, show, member.id)
        ]
        return kit.with_flash(
            request,
            "spending.html",
            session,
            month=first,
            month_key=f"{first:%Y-%m}",
            previous=previous,
            next=following if following <= spending().today() else None,
            show=show,
            rows=rows,
            takeout=spending().takeout_words()
            if first == spending().today().replace(day=1)
            else "",
            takeout_tile={  # WS15: against the budget, with a bar
                "spent": money(spent),
                "budget": money(budget) if budget else "",
                "percent": min(100, round(spent * 100 / budget)) if budget else 0,
                "over": bool(budget) and spent > budget,
                "left": money(abs(budget - spent)) if budget else "",
            },
            business_total=money(sum(s.amount_cents for s in spends if s.business)),
            missing=[  # WS15: a missing receipt, as a banner
                {
                    "spend": m,
                    "money": money(m.amount_cents),
                    "sheet": sheets().expenses.business_sheet(member).id,
                }
                for m in spending().missing_receipts(member, first)
            ],
            takeout_page=app.services.maybe(keys.takeout) is not None,  # 35a
            books=books(member),  # EX1b
            needs=needs_filling(member),  # EX2b
        )

    @router.post("/spending/{spend_id:int}/business")
    async def for_work(request: Request, spend_id: int) -> Response:
        """WS15: the "For work" tick, on their own rows only (with Undo)."""
        session, form = await kit.checked(request)
        back = f"/spending?month={form.get('month', '')}&show={form.get('show', 'all')}"
        on = form.get("on") == "1"
        try:
            spend = spending().get(spend_id)
            if spend.member_id != session.member.id:
                raise InvalidValue("only your own can be for work")
            spending().mark_business(spend_id, session.member, on)
        except InvalidValue as exc:
            return kit.redirect(back, f"{str(exc).capitalize()}.")
        undo = Undo(f"/spending/{spend_id}/business",
                    {"on": "0" if on else "1", "month": str(form.get("month", "")),
                     "show": str(form.get("show", "all"))})  # fmt: skip
        said = (
            f"{spend.place or 'That'} is for work."
            if on
            else f"{spend.place or 'That'} isn't for work."
        )
        return kit.redirect(f"{back}#spend-{spend_id}", said, undo)

    @router.post("/spending/{spend_id:int}/no-receipt")
    async def no_receipt(request: Request, spend_id: int) -> Response:
        """WS15: "It had none"."""
        session, form = await kit.checked(request)
        back = f"/spending?month={form.get('month', '')}"
        try:
            spend = spending().had_no_receipt(spend_id, session.member)
        except InvalidValue as exc:
            return kit.redirect(back, f"{str(exc).capitalize()}.")
        return kit.redirect(back, f"Noted: {spend.place or 'that one'} had no receipt.")

    def needs_filling(member: Any) -> list[dict[str, Any]]:
        asks = app.services.maybe(keys.expense_asks)
        if asks is None:
            return []
        return [
            {
                "sheet": sheet,
                "what": sheets().describe(entry, sheet).split(": ", 1)[1],
                "entry": entry,
                "missing": ", ".join(f.label for f in missing),
            }
            for entry, sheet, missing in asks.needs_filling(member)
        ]

    @router.get("/spending/business.csv")
    def business_csv(request: Request) -> Response:
        session = kit.current(request)
        first = month(request)
        return Response(
            spending().business_csv(session.member, first),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="business-{first:%Y-%m}.csv"'},
        )

    @router.get("/expenses/{sheet_id:int}.csv")
    def sheet_csv(request: Request, sheet_id: int) -> Response:
        """EX3: a sheet as CSV, with each value's status, how sure, and where it came from."""
        found = visible(request, sheet_id)
        if found is None or not found[1].csv_enabled:
            return Response("There's no such sheet to download.", status_code=404)
        _, sheet = found
        try:
            start, end = export.read_range(
                request.query_params.get("from", ""),
                request.query_params.get("to", ""),
                sheets().today(),
            )
        except export.RangeError as exc:
            return Response(f"{exc}.", status_code=400)
        name = export.filename(sheet, start, end)
        return Response(
            export.sheet_csv(sheets(), sheet, start, end),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    def visible(request: Request, sheet_id: int) -> tuple[Any, Sheet] | None:
        session = kit.current(request)
        try:
            sheet = sheets().expenses.sheet(sheet_id)
        except InvalidValue:
            return None
        if sheet.archived_at is not None or not sheets().expenses.can_see(session.member, sheet):
            return None
        return session, sheet

    @router.get("/spending/sheets/{sheet_id:int}", response_class=HTMLResponse)
    def sheet_page(request: Request, sheet_id: int) -> Response:
        found = visible(request, sheet_id)
        if found is None:
            return kit.redirect("/spending", "That sheet isn't one of yours.")
        session, sheet = found
        expenses = sheets().expenses
        first = month(request)
        end = (first + timedelta(days=32)).replace(day=1)
        fields = expenses.fields(sheet.id)
        rows = []
        for entry in expenses.entries([sheet.id], first, end):
            cells = []
            for f in fields:
                value = entry.values.get(f.key)
                if value is None or value.value is None:
                    status = "missing" if f.critical else ""
                    cells.append(
                        {
                            "text": "",
                            "status": status,
                            "word": STATUS_WORDS.get(status, ""),
                            "mark": STATUS_MARKS.get(status, ""),
                            "source": "",
                            "link": "",
                        }
                    )
                    continue
                cells.append(
                    {
                        "text": show(f, value.value),
                        "status": value.status,
                        "word": STATUS_WORDS[value.status],
                        "mark": STATUS_MARKS[value.status],
                        "source": SOURCE_WORDS[value.source_type],
                        "confidence": (
                            f"{round(value.confidence * 100)}% sure"
                            if value.confidence is not None and value.status != "verified"
                            else ""
                        ),
                        "link": sheets().link(value),
                    }
                )
            checked = all(
                v.status == "verified" for v in entry.values.values() if v.value is not None
            )
            rows.append(
                {
                    "entry": entry,
                    "cells": cells,
                    "who": app.store.get_member(entry.member_id).name,
                    "checked": checked,
                    "can_check": sheets().can_check(session.member, entry, sheet),
                }
            )
        totals = [
            {"label": f.label, "total": show(f, sum(r["entry"].get(f.key) or 0 for r in rows))}
            for f in fields
            if f.type in ("money", "number")
        ]
        previous = (first - date.resolution).replace(day=1)
        return kit.with_flash(
            request,
            "expense_sheet.html",
            session,
            sheet=sheet,
            book=expenses.book(sheet.book_id),
            books=books(session.member),
            fields=fields,
            rows=rows,
            totals=totals,
            month=first,
            previous=previous,
            can_change=expenses.can_change(session.member, sheet),
            field_types=FIELD_TYPES,
        )

    @router.post("/spending/sheets/{sheet_id:int}/check/{entry_id:int}")
    async def check_entry(request: Request, sheet_id: int, entry_id: int) -> Response:
        session, _ = await kit.checked(request)
        back = f"/spending/sheets/{sheet_id}"
        try:
            text = sheets().verify(session.member, entry_id)
        except ToolFailed as exc:
            return kit.redirect(back, str(exc))
        return kit.redirect(back, text)

    @router.post("/spending/sheets/{sheet_id:int}/entries")
    async def add_entry(request: Request, sheet_id: int) -> Response:
        """An entry typed on the website: what they type is theirs, so checked."""
        session, form = await kit.checked(request)
        back = f"/spending/sheets/{sheet_id}"
        found = visible(request, sheet_id)
        if found is None:
            return kit.redirect("/spending", "That sheet isn't one of yours.")
        _, sheet = found
        expenses = sheets().expenses
        values: dict[str, Value] = {}
        try:
            for f in expenses.fields(sheet.id):
                value = parse_value(f, str(form.get(f"field_{f.key}", "")), sheets().today())
                if value is not None:
                    values[f.key] = Value.said(value)
            if not values:
                raise InvalidValue("nothing was filled in")
            expenses.add(sheet, session.member, values, origin="website")
        except InvalidValue as exc:
            return kit.redirect(back, f"Not added: {exc}.")
        return kit.redirect(back, "Added.")

    async def owner_form(request: Request, sheet_id: int) -> tuple[Sheet, dict] | Response:
        session, form = await kit.checked(request)
        found = visible(request, sheet_id)
        if found is None or not sheets().expenses.can_change(session.member, found[1]):
            return kit.redirect("/spending", "Only the sheet's owner changes its fields.")
        return found[1], form

    @router.post("/spending/sheets/{sheet_id:int}/fields")
    async def add_field(request: Request, sheet_id: int) -> Response:
        got = await owner_form(request, sheet_id)
        if isinstance(got, Response):
            return got
        sheet, form = got
        back = f"/spending/sheets/{sheet_id}"
        label = " ".join(str(form.get("label", "")).split())
        kind = str(form.get("type", "text"))
        choices = tuple(c.strip() for c in str(form.get("choices", "")).split(",") if c.strip())
        try:
            if kind not in FIELD_TYPES or not label:
                raise InvalidValue("a field needs a name and a type")
            if kind == "choice" and not choices:
                raise InvalidValue("a choice needs its choices, with commas between")
            sheets().expenses.add_field(
                sheet.id,
                FieldDef(field_key(label), label, kind, choices, form.get("critical") == "on"),  # type: ignore[arg-type]
            )
        except InvalidValue as exc:
            return kit.redirect(back, f"Not added: {exc}.")
        return kit.redirect(back, f"Added the {label} field.")

    @router.post("/spending/sheets/{sheet_id:int}/fields/{key}")
    async def change_field(request: Request, sheet_id: int, key: str) -> Response:
        got = await owner_form(request, sheet_id)
        if isinstance(got, Response):
            return got
        sheet, form = got
        back = f"/spending/sheets/{sheet_id}"
        try:
            if form.get("remove") == "yes":
                sheets().expenses.remove_field(sheet.id, key)
                return kit.redirect(back, "Removed that field.")
            sheets().expenses.update_field(
                sheet.id,
                key,
                label=" ".join(str(form.get("label", "")).split()) or None,
                critical=form.get("critical") == "on",
            )
        except InvalidValue as exc:
            return kit.redirect(back, f"Not changed: {exc}.")
        return kit.redirect(back, "Saved.")

    @router.post("/spending/sheets/{sheet_id:int}/settings")
    async def change_sheet(request: Request, sheet_id: int) -> Response:
        got = await owner_form(request, sheet_id)
        if isinstance(got, Response):
            return got
        sheet, form = got
        back = f"/spending/sheets/{sheet_id}"
        expenses = sheets().expenses
        try:
            if form.get("archive") == "yes":
                expenses.archive_sheet(sheet.id)
                return kit.redirect("/spending", f"Put away {sheet.title}. Its entries are kept.")
            title = " ".join(str(form.get("title", "")).split())
            if title and title != sheet.title:
                expenses.rename_sheet(sheet.id, title)
            position = str(form.get("position", "")).strip()
            if position.isdigit() and int(position) >= 1:
                expenses.move_tab(sheet.id, int(position) - 1)
            expenses.set_sheet_options(
                sheet.id,
                prompt_on_missing_critical=form.get("prompt") == "on",
                csv_enabled=form.get("csv") == "on",
                keywords=[k.strip() for k in str(form.get("keywords", "")).split(",") if k.strip()],
            )
        except InvalidValue as exc:
            return kit.redirect(back, f"Not changed: {exc}.")
        return kit.redirect(back, "Saved.")

    return router


FILTERS = ("all", "food", "work", "mine")  # WS15


def shown(spend: Spend, show: str, member_id: int) -> bool:
    if show == "food":
        return spend.kind in ("takeout", "eating_out") and not spend.business
    if show == "work":
        return spend.business
    if show == "mine":
        return spend.member_id == member_id
    return True
