"""Recipes on the website (RC1a, RC6; CK1 retired the kitchen view for /session).

RC1a: the cookbook page under Accounts. A person picks the family's recipe doc in Google's
file picker (scope `drive.file`, so Themi can open that file and nothing else of theirs);
pasting the doc's link also works where Google already lets Themi open it (a doc picked
before, or `make dev`'s fake). The picker page is the one page that loads Google's own
scripts, so it gets its own, wider Content-Security-Policy.
"""

from __future__ import annotations

from dataclasses import fields
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import LinkedAccount, Member
from themi.channels.page_chat import pictures_in
from themi.core.capabilities import PICTURES
from themi.modules import icons
from themi.web.kit import Kit, Undo
from themi_google.connectors.gdocs import DocsError, doc_id_from
from themi_google.connectors.google import DRIVE_FILE_SCOPE
from themi_home import keys
from themi_home.cookbook_own import (
    MAX_TEXT,
    Form,
    NotReady,
    OwnCookbook,
    as_form,
    as_recipe,
    read_text,
)
from themi_home.gram_weights import viewer_lines
from themi_home.quantities import NeedsYield, batch_after, scale_for, scale_line
from themi_home.recipe_card import card_png
from themi_home.recipe_groceries import BAKING_TEXT, SCALED_TEXT, is_baking
from themi_home.recipes import COOKBOOK, TO_TRY, Recipe, Recipes
from themi_home.web import recipe_books

CHECK_TEXT = "Check it against what you pasted, then save it."
CHECK_PICTURE_TEXT = "Check it against your picture, amounts above all, then save it."
NEW_BOOK = "new"  # RC8b: the select's "A new recipe book…"

SCALES = [
    ("½", "half"),
    ("1\u00d7", ""),
    ("2\u00d7", "double"),
    ("3\u00d7", "x3"),
]  # half, 1x, 2x, 3x

PICKER_HEADER = "X-Themi-Page"  # read and removed by the site's security headers


def _origin(url: str) -> str:
    """The scheme and host the browser's Google sign-in sees ("https://themi.example")."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""


def _book_address(key: str, section: str = "", q: str = "") -> str:
    asked = urlencode({k: v for k, v in (("section", section), ("q", q)) if v})
    return recipe_books.BOOKS + quote(key, safe="") + (f"?{asked}" if asked else "")


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def recipes() -> Recipes | None:
        return app.services.maybe(keys.recipes)

    def own_account(member: Member, account_id: int) -> LinkedAccount | None:
        return next((a for a in app.store.linked_accounts(member.id) if a.id == account_id), None)

    @router.get("/accounts/{account_id:int}/cookbook", response_class=HTMLResponse)
    def cookbook_page(request: Request, account_id: int) -> Response:
        session = kit.current(request)
        account = own_account(session.member, account_id)
        book = recipes()
        if account is None or book is None or not book.ready():
            return kit.redirect("/accounts", "That account isn't one of yours.")
        if not account.allows(DRIVE_FILE_SCOPE):
            return kit.redirect(
                "/accounts",
                "Link this account again (with Google Drive ticked) to pick the cookbook.",
            )
        config = book.config
        assert config is not None
        settings = book.settings()
        response = kit.with_flash(
            request,
            "cookbook.html",
            session,
            account=account,
            cookbook=settings,
            to_try=book.settings(TO_TRY),  # F49h
            shelves=[(b, book.count(b.key)) for b in book.shelves()],  # RC8b
            chosen_here=settings["account_id"] == account.id,
            picker=bool(config.picker_api_key and config.project_number),
            client_id=config.client_id,
            picker_key=config.picker_api_key,
            project_number=config.project_number,
            looks=[r for r in book.all(include_charts=True) if r.needs_look],
            origin=_origin(app.services.site_url) or str(request.base_url).rstrip("/"),
        )
        response.headers[PICKER_HEADER] = "picker"
        return response

    @router.post("/accounts/{account_id:int}/cookbook")
    async def choose_cookbook(request: Request, account_id: int) -> Response:
        session, form = await kit.checked(request)
        book = recipes()
        back = f"/accounts/{account_id}/cookbook"
        if book is None:
            return kit.not_set_up("/accounts", "Recipes aren't set up on this server.", "recipes")
        doc_id = doc_id_from(str(form.get("doc", "")))
        if doc_id is None:
            return kit.redirect(back, "That doesn't look like a Google Doc's link.")
        asked = str(form.get("book") or COOKBOOK)
        made = None
        if asked == NEW_BOOK:  # RC8b: a recipe book of its own
            try:
                made = book.add_book(str(form.get("name") or ""))
            except DocsError as exc:
                return kit.redirect(back, str(exc))
            which = made.key
        else:
            known = {b.key for b in book.books()}
            which = asked if asked in known else COOKBOOK  # F49h, RC8b
        try:
            said = await book.choose(session.member, account_id, doc_id, which)
        except DocsError as exc:
            if made is not None:  # a new book that couldn't be read isn't kept
                book.drop_new_book(made.key)
            return kit.redirect(back, str(exc))
        return kit.redirect(back, said)

    @router.post("/accounts/{account_id:int}/cookbook/books/{key}")
    async def change_book(request: Request, account_id: int, key: str) -> Response:
        """RC8b: a book of its own's switches, its name, or stopping reading it."""
        _, form = await kit.checked(request)
        book = recipes()
        back = f"/accounts/{account_id}/cookbook"
        if book is None:
            return kit.not_set_up("/accounts", "Recipes aren't set up on this server.", "recipes")
        try:
            action = str(form.get("action") or "")
            if action == "remove":
                said = book.remove_book(key)
            elif action == "rename":
                said = book.rename_book(key, str(form.get("name") or ""))
            elif action == "sections":  # RC8c
                book.set_sections(
                    key,
                    str(form.get("sub_recipes") or "").split(","),
                    str(form.get("references") or "").split(","),
                )
                said = f"Saved {book.book(key).name}'s sections."
            else:
                book.set_switches(
                    key,
                    meal_ideas=bool(form.get("meal_ideas")),
                    found_unasked=bool(form.get("found_unasked")),
                    save_button=bool(form.get("save_button")),
                )
                said = f"Saved how {book.book(key).name} shows up."
        except DocsError as exc:
            said = str(exc)
        return kit.redirect(back, said)

    @router.post("/accounts/{account_id:int}/cookbook/read")
    async def read_now(request: Request, account_id: int) -> Response:
        await kit.checked(request)
        book = recipes()
        back = f"/accounts/{account_id}/cookbook"
        if book is None or book.doc_id is None:
            return kit.redirect(back, "There's no cookbook yet.")
        result = await book.sync(force=True)
        if result is None:
            return kit.redirect(
                back, book.settings()["problem"] or "The cookbook couldn't be read."
            )
        said = book.summary(result)
        for other in book.books():  # F49h: the other docs too; RC8b: every book's
            if other.role == "main" or not other.doc_id:
                continue
            where = book.doc_name(other.key)
            read = await book.sync(force=True, which=other.key)
            said += " " + (
                book.summary(read, where) if read is not None
                else book.settings(other.key)["problem"] or f"{where} couldn't be read."
            )  # fmt: skip
        return kit.redirect(back, said)

    # ----- RC6: the Recipes page -----------------------------------------------------------

    def book() -> Recipes:
        found = recipes()
        assert found is not None
        return found

    def waiting(member: Member) -> recipe_books.Waiting:
        """RC11: the notes from cooking that are theirs to decide."""
        from themi_home.cooking_notes_wrap import waiting_for

        cooking = app.services.maybe(keys.cooking)
        return waiting_for(cooking, member) if cooking is not None else {}

    @router.get("/recipes", response_class=HTMLResponse)
    def recipes_page(
        request: Request,
        q: str = Query(""),
        section: str = Query(""),
        shelf: str = Query("", alias="book"),
    ) -> Response:
        """RC9: the cookbooks, each a card that opens to its sections."""
        session = kit.current(request)
        if shelf or section:  # RC6's and RC8b's addresses, from before the books had pages
            return kit.redirect(_book_address(shelf or COOKBOOK, section, q))
        return kit.with_flash(
            request,
            "recipes.html",
            session,
            q=q,
            has_cookbook=book().doc_id is not None,
            can_add=may_keep(session.member) and book().doc_id is None,  # TP11
            can_copy=may_keep(session.member) and book().doc_id is not None and not book().ready(),
            can_link=book().may_have_doc(),
            **recipe_books.first_page(book(), q, waiting(session.member)),
        )

    @router.get("/recipes/book/{key}", response_class=HTMLResponse)
    def book_page(
        request: Request, key: str, section: str = Query(""), q: str = Query("")
    ) -> Response:
        """RC9: a book's sections, or the recipes in one of them."""
        session = kit.current(request)
        place = next((p for p in recipe_books.places(book()) if p.key == key), None)
        if place is None:
            return kit.redirect("/recipes", "That recipe book isn't here any more.")
        if section not in place.sections:  # renamed in the doc since: the book's own page
            section = ""
        return kit.with_flash(
            request,
            "recipe_book.html",
            session,
            q=q,
            link=book().link,
            can_add=may_keep(session.member) and key == COOKBOOK and place.own,  # TP11
            **recipe_books.book_page(place, section, q, waiting(session.member)),
        )

    # ----- TP11: a cookbook Themi keeps itself --------------------------------------------------

    def may_keep(member: Member) -> bool:
        return not member.is_child

    def recipe_form(
        request: Request, session: Any, form: Form, *, recipe: Recipe | None = None,
        said: str = "", problem: str = "", status: int = 200,
    ) -> HTMLResponse:  # fmt: skip
        kept = book()
        return kit.with_flash(request, "recipe_form.html", session, status=status, form=form,
            recipe=recipe, said=said, problem=problem, sections=kept.sections_of(COOKBOOK),
        )  # fmt: skip

    async def can_look(member: Member) -> bool:
        """Whether a recipe can be read from a picture of theirs."""
        services = app.services
        return PICTURES in services.capabilities and await services.router.can_see(member.id)

    def typed(form: Any) -> Form:
        return Form(**{f.name: str(form.get(f.name) or "")[:MAX_TEXT] for f in fields(Form)})

    @router.get("/recipes/add", response_class=HTMLResponse)
    async def add_page(request: Request) -> Response:
        session = kit.current(request)
        if not may_keep(session.member) or book().doc_id is not None:
            return kit.redirect("/recipes")
        return kit.with_flash(
            request, "recipe_add.html", session, can_look=await can_look(session.member)
        )

    @router.post("/recipes/add/read", response_class=HTMLResponse)
    async def read_recipe(request: Request) -> Response:
        """Pasted words, or a picture, as a form to check. Nothing is saved yet."""
        session, form = await kit.checked(request)
        if not may_keep(session.member) or book().doc_id is not None:
            return kit.redirect("/recipes")
        text = str(form.get("text") or "")
        if text.strip():
            return recipe_form(request, session, read_text(text), said=CHECK_TEXT)
        pictures, notice = await pictures_in(await request.form())
        if not pictures or not await can_look(session.member):
            return kit.redirect("/recipes/add", notice or "Paste a recipe, or choose a picture.")
        from themi_home.connectors.recipe_page import PageError
        from themi_home.web_recipes import recipe_in_picture  # with Private on, too

        try:
            found = await recipe_in_picture(app.services, session.member, *pictures)
        except PageError as exc:
            return kit.redirect("/recipes/add", str(exc))
        read = Form(
            name=found.name, makes=str(found.makes or ""),
            ingredients="\n".join(found.ingredients), steps="\n".join(t for _, t in found.steps),
            source="a photo",
        )  # fmt: skip
        return recipe_form(request, session, read, said=CHECK_PICTURE_TEXT)

    @router.get("/recipes/type", response_class=HTMLResponse)
    def type_page(request: Request) -> Response:
        session = kit.current(request)
        if not may_keep(session.member) or book().doc_id is not None:
            return kit.redirect("/recipes")
        return recipe_form(request, session, Form())

    @router.post("/recipes/save", response_class=HTMLResponse)
    async def save_new(request: Request) -> Response:
        session, sent = await kit.checked(request)
        if not may_keep(session.member) or book().doc_id is not None:
            return kit.redirect("/recipes")
        form = typed(sent)
        try:
            recipe = as_recipe(form)
        except NotReady as exc:
            return recipe_form(request, session, form, problem=str(exc), status=400)
        same = [r for r in book().all() if r.own and r.name.lower() == recipe.name.lower()]
        if same and not sent.get("again"):  # a second press, or one they have already
            return recipe_form(
                request, session, form, status=400,
                problem=f"There's a {recipe.name} in the cookbook already. Give this one "
                "another name.",
            )  # fmt: skip
        recipe_id = OwnCookbook(book()).add(recipe)
        return kit.redirect(f"/recipes/{recipe_id}", f"{recipe.name} is in the cookbook.")

    def own_recipe(recipe_id: int, member: Member) -> Recipe | None:
        recipe = book().get(recipe_id)
        fine = recipe is not None and recipe.own and may_keep(member) and not recipe.is_chart
        return recipe if fine else None

    @router.get("/recipes/{recipe_id:int}/edit", response_class=HTMLResponse)
    def edit_page(request: Request, recipe_id: int) -> Response:
        session = kit.current(request)
        recipe = own_recipe(recipe_id, session.member)
        if recipe is None or recipe.removed:
            return kit.redirect(f"/recipes/{recipe_id}")
        return recipe_form(request, session, as_form(recipe), recipe=recipe)

    @router.post("/recipes/{recipe_id:int}/edit", response_class=HTMLResponse)
    async def save_edit(request: Request, recipe_id: int) -> Response:
        session, sent = await kit.checked(request)
        kept = own_recipe(recipe_id, session.member)
        if kept is None or kept.removed:
            return kit.redirect(f"/recipes/{recipe_id}")
        form = typed(sent)
        try:
            recipe = as_recipe(form)
        except NotReady as exc:
            return recipe_form(request, session, form, recipe=kept, problem=str(exc), status=400)
        OwnCookbook(book()).change(kept, recipe)
        return kit.redirect(f"/recipes/{recipe_id}", f"Saved {recipe.name}.")

    @router.post("/recipes/{recipe_id:int}/remove")
    async def take_out(request: Request, recipe_id: int) -> Response:
        """Out of the cookbook, with Undo."""
        session, sent = await kit.checked(request)
        recipe = own_recipe(recipe_id, session.member)
        if recipe is None:
            return kit.redirect("/recipes")
        if sent.get("back"):
            OwnCookbook(book()).put_back(recipe)
            return kit.redirect(f"/recipes/{recipe_id}", f"{recipe.name} is back.")
        OwnCookbook(book()).remove(recipe)
        undo = Undo(f"/recipes/{recipe_id}/remove", {"back": "1"})
        return kit.redirect("/recipes", f"Took {recipe.name} out of the cookbook.", undo)

    @router.post("/recipes/keep-here")
    async def keep_here(request: Request) -> Response:
        """A Google Doc's recipes, copied into Themi; the Doc stays as it is."""
        session, _ = await kit.checked(request)
        if not may_keep(session.member) or book().doc_id is None:
            return kit.redirect("/recipes")
        count = OwnCookbook(book()).keep_here()
        what = recipe_books.plural(count, "recipe")
        return kit.redirect("/recipes", f"Themi keeps the cookbook now: {what}.")

    @router.get("/recipes/export")
    def export(request: Request) -> Response:
        kit.current(request)
        return Response(
            OwnCookbook(book()).export(),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="cookbook.md"'},
        )

    def scaled(recipe: Recipe, said: str) -> tuple[float, str | None]:
        try:
            return scale_for(said, recipe.makes), None
        except NeedsYield:
            return 1.0, (
                f"{recipe.name} doesn't say how many it makes. Tell Themi in chat, or pick "
                "½, 2\u00d7 or 3\u00d7."
            )
        except ValueError:
            return 1.0, "That isn't an amount to scale by."

    def cook_words(said: str, factor: float) -> str:
        """RC10: "Cook this", with how much of it when it isn't as written."""
        if factor == 1:
            return "Cook this"
        label = next((label for label, value in SCALES if value and value == said), None)
        after = batch_after(said, factor)
        if label is None and after.startswith("for "):
            return f"Cook this {after}"
        return f"Cook this, {label or after}"

    # CK1: RC6's kitchen view is retired; the cook screen on /session took its place.
    @router.get("/recipes/kitchen")
    @router.get("/recipes/kitchen/state")
    def kitchen() -> Response:
        return kit.redirect("/session")

    @router.post("/recipes/kitchen/{session_id:int}/{action}")
    def kitchen_move(session_id: int, action: str) -> Response:
        return kit.redirect("/session")

    @router.get("/recipes/{recipe_id:int}/card.png")
    async def recipe_card_png(request: Request, recipe_id: int) -> Response:
        """DC10: the recipe as a picture, to keep or print."""
        session = kit.current(request)
        recipe = book().get(recipe_id)
        if recipe is None or recipe.removed or recipe.is_chart:
            return kit.redirect("/recipes", "That recipe isn't in the cookbook any more.")
        png = await card_png(app.services, session.member, recipe)
        if png is None:
            return kit.redirect(f"/recipes/{recipe_id}", "The picture couldn't be drawn.")
        return Response(png, media_type="image/png")

    @router.get("/recipes/{recipe_id:int}", response_class=HTMLResponse)
    def recipe_page(request: Request, recipe_id: int, scale: str = Query("")) -> Response:
        session = kit.current(request)
        recipe = book().get(recipe_id)
        if recipe is None or recipe.removed:
            return kit.redirect("/recipes", "That recipe isn't in the cookbook any more.")
        factor, problem = scaled(recipe, scale)
        show = viewer_lines(app.services, session.member.id)  # GW2: "With grams"
        lines = [show(scale_line(i.text, factor).line) for i in recipe.ingredients]
        return kit.with_flash(
            request,
            "recipe.html",
            session,
            recipe=recipe,
            **recipe_books.whereabouts(book(), recipe),
            lines=recipe_books.lines_of(recipe, lines),
            steps=recipe_books.steps_of(recipe),
            icon=icons.COOKING,
            scale=scale if not problem else "",
            makes=round(recipe.makes * factor) if recipe.makes else None,
            cook_words=cook_words(scale, factor),
            can_shop=app.services.maybe(keys.recipe_groceries) is not None,
            can_cook=app.services.maybe(keys.cooking) is not None,
            batch=batch_after(scale, factor) if factor != 1 else "",  # F64c
            scales=SCALES,
            notes=[SCALED_TEXT] + ([BAKING_TEXT] if is_baking(recipe) else [])
            if factor != 1
            else [],
            problem=problem,
            link=book().link(recipe),
            can_edit=may_keep(session.member) and recipe.own and not recipe.is_chart,  # TP11
            chart=recipe.chart,
            **cooking_notes(session.member, recipe),  # CF6
            **kid_steps(session.member, recipe),  # KL7
        )

    def kid_steps(member: Member, recipe: Recipe) -> dict[str, Any]:
        """KL7: for her parents, each step's "For Allie" tag."""
        school = app.services.maybe(keys.school_jobs)  # KS8: "Allie's recipe"
        night = school.recipe_night if school is not None else None
        whose = night.whose(recipe.id) if night is not None else ""
        found = app.services.maybe(keys.kid_steps)
        if found is None or recipe.is_chart or not found.may_tag(member):
            return {"kid_names": "", "kid_tagged": set(), "kid_recipe": whose}
        return {"kid_names": found.names(), "kid_tagged": found.tagged(recipe), "kid_recipe": whose}

    def cooking_notes(member: Member, recipe: Recipe) -> dict[str, Any]:
        from themi_home import cooking_notes_wrap as wrap
        from themi_home.cooking_notes import CHIPS, LINE_CHIPS

        cooking = app.services.maybe(keys.cooking)
        if cooking is None or cooking.notes is None or recipe.is_chart:
            return {"noted": {}, "loose": [], "undecided": 0, "cook_changes": [],
                    "note_chips": [], "line_chips": [], "recipe_notes": recipe.notes}  # fmt: skip
        # RC11: each under its own step or line; the rest after the steps
        noted: dict[str, list[dict[str, Any]]] = {}
        for note in wrap.page_notes(cooking, recipe, member):
            noted.setdefault(recipe_books.anchor(note["at"]), []).append(note)
        loose = noted.pop("cook-notes", [])
        placed = [n for notes in noted.values() for n in notes]
        return {
            "noted": noted,
            "loose": [n for n in loose if not n["kept"]],  # kept: with the recipe's notes
            "undecided": len(wrap.waiting_for(cooking, member).get(recipe.id, ())),
            "cook_changes": wrap.page_history(cooking, recipe),
            "note_chips": list(CHIPS),
            "line_chips": list(LINE_CHIPS),
            "recipe_notes": [t for t in recipe.notes if t not in {n["kept"] for n in placed}],
        }

    def back(recipe_id: int, form: Any, at: str = "") -> str:
        """RC11: the recipe's page, at the amount it showed, at the step they were on."""
        return recipe_books.recipe_address(recipe_id, str(form.get("scale", "")), at)

    @router.post("/recipes/{recipe_id:int}/note")
    async def page_note(request: Request, recipe_id: int) -> Response:
        """CF9: a note on a step or an ingredient line, from the recipe's page. Sorted while
        the page reloads: a display fix applies at once, a change or a note is offered."""
        from themi_home import cooking_notes_wrap as wrap

        signed, form = await kit.checked(request)
        cooking = app.services.maybe(keys.cooking)
        recipe = book().get(recipe_id)
        if recipe is None or cooking is None or cooking.notes is None:
            return kit.redirect("/recipes", "That recipe isn't in the cookbook any more.")

        def number(name: str) -> int | None:
            value = str(form.get(name, ""))
            return int(value) if value.isdigit() else None

        member = app.store.get_member(signed.member.id)
        note = cooking.notes.add_on_page(
            recipe, member, step=number("step"), line=number("line"),
            chip=str(form.get("chip", "")), said=str(form.get("said", "")),
        )  # fmt: skip
        if note is None:
            return kit.redirect(back(recipe_id, form), "There was nothing to note.")
        note = await cooking.notes.sort(note)
        at = recipe_books.anchor(wrap.place_of(note, recipe))
        said = {
            "fixed": "Noted, and fixed on Themi's side.",
            "reported": "Noted for the developer, thanks.",
        }.get(note.status, "Noted.")
        return kit.redirect(back(recipe_id, form, at), said)

    @router.post("/recipes/{recipe_id:int}/notes/{note_id:int}")
    async def decide_note(request: Request, recipe_id: int, note_id: int) -> Response:
        """CF6: a note from cooking decided on the recipe's page, by whoever decides it."""
        from themi_home import cooking_notes_wrap as wrap

        signed, form = await kit.checked(request)
        cooking = app.services.maybe(keys.cooking)
        notes = cooking.notes if cooking is not None else None
        note = notes.get(note_id) if notes is not None else None
        action = str(form.get("action", ""))
        if cooking is None or notes is None or note is None:
            return kit.redirect(f"/recipes/{recipe_id}", "That note isn't here any more.")
        if note.recipe_id != recipe_id or action not in wrap.NOTE_TAPS:
            return kit.redirect(f"/recipes/{recipe_id}", "That note isn't here any more.")
        member = app.store.get_member(signed.member.id)
        if member.id != wrap.decider(cooking, note) or note.status not in wrap.PAGE_STATUSES:
            return kit.redirect(back(recipe_id, form))
        recipe = book().get(recipe_id)
        at = recipe_books.anchor(wrap.place_of(note, recipe)) if recipe is not None else ""
        said = await wrap.decide(notes, note, member, action)
        done = "OK." if action == "wrap_note_ok" else "It's here for whenever."
        return kit.redirect(back(recipe_id, form, at), said or done)

    @router.post("/recipes/{recipe_id:int}/changes/{edit_id:int}/undo")
    async def undo_change(request: Request, recipe_id: int, edit_id: int) -> Response:
        """CF6: [Undo] on a change made from a note, while the doc has Themi's words."""
        from themi_home.cookbook_edit import Rejected

        signed, form = await kit.checked(request)
        cooking = app.services.maybe(keys.cooking)
        edits = cooking.notes.edits if cooking is not None and cooking.notes else None
        row = app.store.db.one("SELECT recipe_id FROM cookbook_edits WHERE id = ?", (edit_id,))
        if edits is None or row is None or row["recipe_id"] != recipe_id:
            return kit.redirect(f"/recipes/{recipe_id}", "That change isn't here any more.")
        try:
            outcome = await edits.stage_undo(app.store.get_member(signed.member.id), edit_id)
        except Rejected:
            return kit.redirect(f"/recipes/{recipe_id}", "That change is undone already.")
        return kit.redirect(back(recipe_id, form, "changes"), outcome.message)

    @router.post("/recipes/{recipe_id:int}/groceries")
    async def to_groceries(request: Request, recipe_id: int) -> Response:
        signed, form = await kit.checked(request)
        recipe = book().get(recipe_id)
        groceries = app.services.maybe(keys.recipe_groceries)
        if recipe is None or groceries is None:
            return kit.redirect("/recipes", "That recipe isn't in the cookbook any more.")
        said = str(form.get("scale", ""))
        factor, problem = scaled(recipe, said)
        if problem:
            return kit.redirect(f"/recipes/{recipe_id}", problem)
        member = app.store.get_member(signed.member.id)
        await groceries.send(member, await groceries.build(member, [recipe], factor, said))
        return kit.redirect(back(recipe_id, form), "The grocery card is in your chat with Themi.")

    @router.post("/recipes/{recipe_id:int}/cook")
    async def cook(request: Request, recipe_id: int) -> Response:
        signed, form = await kit.checked(request)
        recipe = book().get(recipe_id)
        cooking = app.services.maybe(keys.cooking)
        if recipe is None or cooking is None or recipe.is_chart:
            return kit.redirect("/recipes", "That recipe can't be cooked step by step.")
        said = str(form.get("scale", ""))
        factor, problem = scaled(recipe, said)
        if problem:
            return kit.redirect(f"/recipes/{recipe_id}", problem)
        member = app.store.get_member(signed.member.id)
        # F41b (bug #198): started here, it stays on the screen; chat hears nothing of it
        await cooking.start(member, recipe, scale=factor, scale_said=said, from_page=True)
        return kit.redirect("/session", f"Cooking {recipe.name} on this screen.")

    return router
