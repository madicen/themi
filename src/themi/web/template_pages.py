"""TP5: the templates, to choose from (`/modules/templates`).

A card for each one installed, with who it's for, what it needs and, with Private ticked,
what it would go without. Everything but the title and the sentence is worked out from its
modules. Choosing one lists what turns on and off before anything is saved; with Private,
its own page (`themi.web.private_page`) comes next, since that's where its conditions are.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.config import (
    Template,
    available_modules,
    installed_templates,
    template_packages,
    template_title,
)
from themi.modules import Module
from themi.modules.groups import AI, TALKING, group_of, known_groups, members
from themi.modules.hubs import needs_of, switchable
from themi.modules.planning import Planner, TemplateSwitch
from themi.modules.portal import Portal
from themi.modules.shelves import needs_settings
from themi.web.kit import Kit
from themi.web.modules_page import SIGN_IN_AGAIN, recently_signed_in, spoken_list
from themi.web.private_page import COMES_ON

PAGE = "/modules/templates"
FEW = 4  # titles named on a card before "and N more"
MOST = 0.4  # with this much of it kept off by Private, little is left of what it's for


@dataclass(frozen=True)
class TemplateCard:
    name: str
    title: str
    who: str
    count: int  # of its modules that would be on
    needs: str  # "a Google account and Telegram"
    better_with: str  # what else it can use, once it's linked
    without: str  # with Private: what it goes without
    little_left: bool  # with Private: it would be little use
    current: bool


def few(words: list[str]) -> str:
    return spoken_list(words if len(words) <= FEW else [*words[:FEW], f"{len(words) - FEW} more"])


def template_card(template: Template, planner: Planner, private: bool) -> TemplateCard:
    known = planner.known
    listed = [n for n in template.modules if n in known]
    lost = [n for n in listed if private and planner.contacts(n)]
    on = [n for n in listed if n not in lost]
    built_on = {r for n in on for r in needs_of(n, known, on)}
    needs, better = [], []
    for n in on:
        cls = known[n]
        if cls.kind == "ai" or not (cls.needs_accounts or needs_settings(cls)):
            continue
        if private and cls.outside and cls.outside.when == "part":
            continue  # what it asks for is for the part that stops
        what = cls.needs_accounts.what if cls.needs_accounts else cls.title or n
        # what it's reached through, and what others in it stand on; not someone's fridge
        first = cls.kind == "channel" or (n in built_on and not group_of(cls).devices)
        (needs if first else better).append(what if first else cls.title or n)
    # its AIs and chats are replaced by ones at home, so they aren't what's lost
    own = [n for n in listed if group_of(known[n]).id not in (AI.id, TALKING.id)]
    gone = [n for n in own if n in lost]
    roots = [n for n in gone if not any(r in gone for r in planner.needs(n))]
    return TemplateCard(
        template.name,
        template.title or template.name,
        template.who,
        len({*on, *COMES_ON} if private else on),
        spoken_list(needs),
        few(better),
        few([known[n].title or n for n in (*roots, *(g for g in gone if g not in roots))]),
        len(gone) > len(own) * MOST,
        template.name == planner.template,
    )


def template_by_group(
    switch: TemplateSwitch, known: dict[str, type[Module]]
) -> list[tuple[str, list[str], list[str]]]:
    """MP7: what a template switch turns off and on, group by group: (group, off, on)."""
    gone = [n for name, more in switch.off for n in (name, *more)]
    out = []
    for group in known_groups(known.values()):
        own = set(members(group, known))
        off = sorted((known[n].title or n) for n in gone if n in own)
        on = sorted((known[n].title or n) for n in switch.on if n in own)
        if off or on:
            out.append((group.title, off, on))
    return out


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def portal() -> Portal:
        return app.services.get(Portal)

    @router.get(PAGE, response_class=HTMLResponse)
    def templates_page(request: Request, private: str = "") -> HTMLResponse:
        session = kit.admin(request)
        planner = portal().planner()
        with_private = private == "1" or planner.private
        return kit.with_flash(
            request,
            "templates.html",
            session,
            cards=[template_card(t, planner, with_private) for t in installed_templates()],
            private=with_private,
            private_on=planner.private,
        )

    @router.post("/modules/template", response_class=HTMLResponse)
    async def template(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        chosen = str(form.get("template", ""))
        if chosen not in template_packages():
            return kit.redirect(PAGE, f"There's no template called {chosen}.")
        if not recently_signed_in(session):
            return kit.redirect(PAGE, SIGN_IN_AGAIN)
        planner = portal().planner()
        title = template_title(chosen)
        private = form.get("private") == "1" and not planner.private
        if chosen == planner.template:
            if private:
                return kit.redirect("/modules/private")
            return kit.redirect(PAGE, f"This Themi is on the {title} template already.")
        if form.get("confirmed") != "1":
            known = switchable(available_modules())
            switch = planner.switch_template(chosen, private)
            return kit.with_flash(
                request,
                "template_confirm.html",
                session,
                switch=switch,
                named=title.lower(),
                private=private,
                title=lambda n: known[n].title or n if n in known else n,
                by_group=template_by_group(switch, known),  # MP7
            )
        planner.use_template(chosen)
        portal().save(planner, session.member, f"switched to the {title} template")
        if private:
            return kit.redirect(
                "/modules/private", f"Saved: the {title} template. Private is the next step."
            )
        return kit.redirect(
            "/modules", f"Saved: the {title} template. It changes when Themi restarts."
        )

    return router
