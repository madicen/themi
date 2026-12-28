"""SP4: the Modules page, for admins: what this Themi is made of, each module's state, what
it needs and what needs it, its settings and its guide.

It's an ordinary page in the Admin menu, used for the first setup and every change after.
The badges come from what happened at the last start (`services.start_report`), the draft
of changes waiting for a restart (`config_drafts`), and, for modules people link on the
website, whether anyone has.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field, replace
from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, Response

from themi import clock, region
from themi.accounts import AccountsError
from themi.config import InstanceConfig, available_modules, template_packages
from themi.localtime import to_utc_iso
from themi.modules import Module, StartReport, icons
from themi.modules.groups import (
    OTHER,
    ModuleGroup,
    group_of,
    guests,
    icon_of,
    known_groups,
    members,
    parent_in_group,
    starter,
    tree,
)
from themi.modules.guides import guide
from themi.modules.planning import Change, Planner, TemplateSwitch
from themi.modules.portal import Portal, PortalError
from themi.modules.settings import FieldSpec, fields, value_sources
from themi.modules.shelves import comes_with, if_you_have, needs_settings, ready, to_set_up
from themi.modules.store import Draft, DraftStore, ModuleSecrets
from themi.web import model_forms
from themi.web.auth import Session
from themi.web.core_rows import CORE_ROWS
from themi.web.kit import Kit
from themi.web.markdown import render
from themi.web.setting_rows import linked_rows, offered

# SP5: saving a secret, testing with new secrets and switching template need a sign-in
# this recent
RECENT_SIGN_IN = timedelta(minutes=15)
SIGN_IN_AGAIN = (
    "For that, sign in again first: it's been a while since you did. Sign out, then use "
    "a new link (send /site to Themi), or sign in with Google."
)


# The pages of these a form can come back to
MODULES_PAGE = re.compile(r"/modules(/browse|/group/[a-z0-9_]+|/[a-z0-9_]+)?")


def recently_signed_in(session: Session) -> bool:
    began = session.signed_in_at
    return began is not None and clock.now() - began < RECENT_SIGN_IN


# The badge each state shows: (words, the chip's colour)
BADGES = {
    "waiting": ("Waiting for restart", "info"),
    "failed": ("Couldn't start", "bad"),
    "needs_settings": ("Needs settings", "warn"),
    "needs_library": ("Not in this install", "warn"),
    "needs_account": ("Needs an account linked", "warn"),
    "on": ("On", "good"),
    "private": ("Private keeps this off", "info"),  # TP2
    "off": ("Off", ""),
}


@dataclass(frozen=True)
class Card:
    name: str
    title: str
    summary: str
    kind: str
    badge: str  # a key of BADGES
    reason: str = ""  # why it isn't on, from the start report
    icon: str = icons.MODULES  # MP9: its own, in its group's colour
    tint: str = OTHER.tint
    words: str = ""  # MP10: what a search looks through

    @property
    def badge_words(self) -> str:
        return BADGES[self.badge][0]

    @property
    def badge_colour(self) -> str:
        return BADGES[self.badge][1]


@dataclass(frozen=True)
class Row:
    """A card on Browse, on a group's page or in what a search found, with its switch."""

    card: Card
    on: bool = False  # MP6: on, or coming on at the restart
    held: bool = False  # TP4: Private keeps it off, so it has no switch
    # MP11: for one that's off: its cost, what it asks for and what comes on with it; and
    # what an add-on of an add-on builds on
    facts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Pick:
    """MP2: a module on a review sheet, ticked or not; `fixed` when it's on already."""

    card: Card
    checked: bool
    fixed: bool = False
    note: str = ""


@dataclass(frozen=True)
class Offer:
    """MP2: an extra on a review sheet: `field` is the form's name for it (`spare`)."""

    card: Card
    field: str
    checked: bool = False
    note: str = ""


def _note(cls: type[Module]) -> str:
    """What a module asks for on a sheet: an account, or its cost."""
    if cls.needs_accounts is not None:
        return f"Needs {cls.needs_accounts.what} linked"
    return cls.cost


def count_words(on: int, total: int) -> str:
    """MP10: how much of a group is on."""
    if not on:
        return f"{total} to look at"
    if on == total:
        return "On" if total == 1 else f"All {on} on"
    return f"{on} of {total} on"


FIRST = 6  # MP10: what a group shows on Yours before "Show 7 more"


@dataclass(frozen=True)
class Mine:
    """MP10: a group on Yours: its modules that are on, the first few and the rest."""

    group: ModuleGroup
    count: str
    first: list[Card]
    rest: list[Card]


@dataclass(frozen=True)
class Lead:
    """MP11: on a group's page, a module others in the group build on, and those."""

    row: Row
    add_ons: list[Row]


def in_page_order(group: ModuleGroup, known: dict[str, type[Module]]) -> list[tuple[str, int]]:
    """A group's own modules as its page has them: each with how far down it is."""
    return tree(members(group, known), known, {n: c.title or n for n, c in known.items()})


def yours(
    known: dict[str, type[Module]], cards: dict[str, Card], mine: set[str], desired: set[str]
) -> list[Mine]:
    """MP10: every group with something on, in the page's order."""
    out = []
    for group in known_groups(known.values()):
        own = in_page_order(group, known)
        found = [cards[n] for n, _ in own if n in mine]
        if found:
            cut = FIRST if len(found) > FIRST + 1 else len(found)
            count = count_words(sum(n in desired for n, _ in own), len(own))
            out.append(Mine(group, count, found[:cut], found[cut:]))
    return out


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


# MP10: the badges "Couldn't start" lists, and those "Almost working" does
BROKEN = ("failed", "needs_library")
ONE_STEP = ("needs_settings", "needs_account")


def next_step(card: Card, cls: type[Module]) -> tuple[Card, str, str, str]:
    """MP10: what gets it going: (card, what it needs, the button, where that's done)."""
    need = cls.needs_accounts
    if card.badge == "needs_account" and need is not None:
        verb = need.step.split()[0]  # "Link the Roborock account.", "Set the home address."
        return card, f"{verb} {need.what}.", need.step, f"/modules/{card.name}#accounts"
    reason = f"{card.reason[:1].upper()}{card.reason[1:]}." if card.reason else ""
    return card, reason or "It needs its settings.", "Fill it in", f"/modules/{card.name}#server"


@dataclass(frozen=True)
class FieldView:
    spec: FieldSpec
    source: str  # environment, stored, file, default
    value: Any = None  # plain fields only; never a secret's value
    ending: str = ""  # a stored secret's last four characters
    waiting: bool = False  # the draft changes it
    copied: bool = False  # SP8a: set on the server, and copied into Themi already
    metric: bool = False  # HH12: `value` is in metric units; it's kept in US ones


def linked_already(cls: type[Module], services: Any) -> bool:
    """F83g: someone has linked an account this module can't use here (Michael's Keep list
    waited six weeks for a library the image didn't have, and nothing said so)."""
    need = cls.needs_accounts
    if need is None or not need.linked_when or not need.already:
        return False
    try:
        return services.store.db.scalar(need.linked_when) is not None
    except sqlite3.OperationalError:
        return False  # its tables come with its first install


@dataclass
class Overview:
    """Everything the page needs, read once per request."""

    known: dict[str, type[Module]]
    report: StartReport
    draft: Draft | None
    built: dict[str, Module] = field(default_factory=dict)  # the modules running now
    planner: Planner | None = None  # TP4: for what Private keeps off

    def card(self, name: str, services: Any) -> Card:
        cls = self.known[name]
        status = self.report.modules.get(name)
        state = status.state if status else "off"
        if self.draft is not None and self._changed(name):
            badge = "waiting"
        elif state == "failed":
            badge = "failed"
        elif state == "not_set_up":
            badge = "needs_settings"
        elif state == "needs_library":
            badge = "needs_library"
        elif state != "on" and self.planner is not None and self.planner.why_held(name):
            badge = "private"  # TP4: whether it was asked for or not
        elif state == "on":
            module = self.built.get(name)
            linked = module.accounts_linked(services) if module is not None else None
            badge = "needs_account" if linked is False else "on"
        else:
            badge = "off"
        reason = status.reason if status and state != "on" else ""
        if badge == "private" and self.planner is not None:
            reason = f"Private is on, and {self.planner.why_held(name)}."
        if badge == "needs_library" and linked_already(cls, services):
            assert cls.needs_accounts is not None
            reason += f". {cls.needs_accounts.already}"
        return Card(
            name,
            cls.title or name,
            cls.summary,
            cls.kind,
            badge,
            reason,
            icon_of(cls),
            group_of(cls).tint,
            # FR1: with the module's other words for it, and its group's title
            " ".join(
                (name.replace("_", " "), cls.title, cls.summary, *cls.aliases, group_of(cls).title)
            ).lower(),
        )

    def _changed(self, name: str) -> bool:
        draft = self.draft
        assert draft is not None
        return name in draft.modules or name in draft.sections or name in draft.secrets

    def required_by(self, name: str) -> list[str]:
        return sorted(n for n, c in self.known.items() if name in c.requires)

    def improves(self, name: str) -> list[str]:
        """Modules that use this one when it's there (it's in their `optional`)."""
        return sorted(n for n, c in self.known.items() if name in c.optional)


def overview(kit: Kit) -> Overview:
    services = kit.app.services
    return Overview(
        available_modules(),
        services.start_report,
        DraftStore(kit.app.db).get(),
        {m.name: m for m in kit.app.modules},
        services.get(Portal).planner(),
    )


def field_views(kit: Kit, name: str, draft: Draft | None) -> list[FieldView]:
    cls = available_modules()[name]
    if cls.settings is None:
        return []
    services = kit.app.services
    portal = services.get(Portal)
    config: InstanceConfig = portal.planner(draft).as_config()  # the draft's values shown
    section = config.sections.get(name, {})
    stored: dict[str, Any] = dict(ModuleSecrets(kit.app.db, kit.app.store.cipher).info(name))
    for key, token in (draft.secrets.get(name, {}) if draft else {}).items():
        if token is None:
            stored.pop(key, None)
        else:
            value = draft.secret(kit.app.store.cipher, name, key) if draft else None
            stored[key] = SimpleNamespace(ending=value.reveal()[-4:] if value else "")
    sources = value_sources(cls.settings, services.environment, section, stored)
    out = []
    for spec in fields(cls.settings):
        source = sources[spec.name]
        waiting = draft is not None and (
            spec.name in draft.sections.get(name, {}) or spec.name in draft.secrets.get(name, {})
        )
        copied = source == "environment" and (
            spec.name in stored if spec.secret else spec.name in section
        )
        if spec.secret:
            ending = stored[spec.name].ending if source == "stored" else ""
            out.append(FieldView(spec, source, None, ending, waiting, copied))
            continue
        if source == "environment":
            value = services.environment.get(spec.env, "")
        elif source == "file":
            value = section.get(spec.name)
        else:
            value = spec.default
        out.append(FieldView(spec, source, value, "", waiting, copied))
    return out if in_us_units(out) else [in_metric(v) for v in out]


def in_us_units(views: list[FieldView]) -> bool:
    """HH12: the units a module was given for itself, else the household's."""
    own = next((str(v.value or "") for v in views if v.spec.name == "units"), "")
    return own.upper() == "F" if own else region.current().fahrenheit


def in_metric(view: FieldView) -> FieldView:
    measure = view.spec.measure
    if measure is None or view.value in (None, ""):
        return view
    label = view.spec.label.replace(f"({measure.us})", f"({measure.metric})")
    try:
        shown = measure.shown(view.value)
    except ValueError:  # not a number, in the environment
        return view
    return replace(view, spec=replace(view.spec, label=label), value=shown, metric=True)


@dataclass(frozen=True)
class Waiting:
    """MP12: what the bar for changes waiting says."""

    said: str
    names: str  # what waits, by name: two, then how many more
    can_undo: bool


def waiting(draft: Draft) -> Waiting:
    known = available_modules()
    names = [f"the {draft.template} template"] if draft.template else []
    if draft.private is not None:  # TP4
        names.append(f"Private {'on' if draft.private else 'off'}")
    names += [
        (known[n].title or n) if n in known else n
        for n in dict.fromkeys((*draft.modules, *draft.sections, *draft.secrets))
    ]
    names += [f"what the {role} role may use" for role in draft.roles]
    few = names if len(names) <= 3 else [*names[:2], f"{len(names) - 2} more"]
    said = spoken_list(few)
    count = draft.count()
    return Waiting(
        f"{count} {'change waits' if count == 1 else 'changes wait'} for a restart.",
        f"{said[:1].upper()}{said[1:]}",
        draft.can_undo_last(),
    )


def spoken_list(words: list[str]) -> str:
    """ "a", "a and b", "a, b and c"."""
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def pending(member: Any) -> Waiting | None:
        """SP5: the bar on every admin page while changes wait for a restart."""
        if member is None or not member.is_admin:
            return None
        draft = DraftStore(app.db).get()
        return waiting(draft) if draft and draft.count() else None

    kit.templates.env.globals["pending_changes"] = pending

    def portal() -> Portal:
        return app.services.get(Portal)

    @dataclass(frozen=True)
    class Shown:
        """What every list of modules on these pages is made from."""

        view: Overview
        planner: Planner
        desired: set[str]
        cards: dict[str, Card]

        @property
        def counts(self) -> dict[str, int]:
            on = len(self.desired & set(self.cards))
            return {"on": on, "off": len(self.cards) - on}

        def row(self, name: str, *also: str) -> Row:
            known = self.view.known
            cls = known[name]
            if name in self.desired:
                return Row(self.cards[name], True, facts=also)
            if why := self.planner.why_held(name):  # TP4
                return Row(self.cards[name], False, True, (*also, f"{why[:1].upper()}{why[1:]}"))
            coming = [self.cards[n].title for n in comes_with(name, known, self.desired)]
            facts = (
                cls.cost,
                to_set_up(cls),
                f"Comes with {spoken_list(coming)}" if coming else "",
            )
            return Row(self.cards[name], facts=(*also, *(f for f in facts if f)))

        def found(self, q: str) -> list[Row]:
            """MP10: what a search finds, on or off: those it names first."""
            words = q.lower()
            hits = [n for n, c in self.cards.items() if words in c.words]

            def key(n: str) -> tuple[bool, str]:
                title = self.cards[n].title.lower()
                return words not in title, title

            known = self.view.known
            return [self.row(n, f"In {group_of(known[n]).title}") for n in sorted(hits, key=key)]

    def shown() -> Shown:
        view = overview(kit)
        planner = portal().planner(view.draft)
        cards = {name: view.card(name, app.services) for name in view.known}
        return Shown(view, planner, set(planner.desired()), cards)

    @router.get("/modules", response_class=HTMLResponse)
    def modules_page(request: Request, q: str = "", show: str = "") -> Response:
        """MP10: Yours, what's on, where the Modules page opens. The old list's `?show=` and
        `?only_on=1` still lead to what they showed."""
        session = kit.admin(request)
        q = q.strip()
        if show in ("off", "all"):
            return kit.redirect(f"/modules/browse?q={quote(q)}" if q else "/modules/browse")
        if show == "attention" and not q:
            return kit.redirect("/modules#attention")
        have = shown()
        view, cards = have.view, have.cards
        by_title = sorted(cards.values(), key=lambda c: c.title.lower())
        broken = [c for c in by_title if c.badge in BROKEN]
        steps = [next_step(c, view.known[c.name]) for c in by_title if c.badge in ONE_STEP]
        # running, or about to be, or trying to
        mine = {n for n, c in cards.items() if c.badge not in ("off", "private")}
        return kit.with_flash(
            request,
            "modules.html",
            session,
            q=q,
            counts=have.counts,
            found=have.found(q) if q else [],
            warnings=view.report.warnings({c.name for c in broken} | {s[0].name for s in steps}),
            broken=broken,
            steps=steps,
            groups=yours(view.known, cards, mine, have.desired),
            template=have.planner.template,
            templates=sorted(template_packages()),
            draft=view.draft,
            private=have.planner.private,  # TP4
            held=len(have.planner.held()),
            audit=portal().audit.recent(),
            last_good=bool(view.report.failed()) and portal().last_good() is not None,
        )

    @router.get("/modules/browse", response_class=HTMLResponse)
    def browse_page(request: Request, q: str = "") -> HTMLResponse:
        """MP11: everything Themi could help with: two short shelves, then a tile a group."""
        session = kit.admin(request)
        q = q.strip()
        have = shown()
        known = have.view.known
        free = {n: c for n, c in known.items() if not have.planner.why_held(n)}  # TP4
        tiles = []
        for group in known_groups(known.values()):
            own = members(group, known)
            words = " ".join(have.cards[n].words for n in own) or group.title.lower()
            count = count_words(sum(n in have.desired for n in own), len(own))
            tiles.append((group, count, words))
        return kit.with_flash(
            request,
            "modules_browse.html",
            session,
            q=q,
            counts=have.counts,
            found=have.found(q) if q else [],
            ready=[have.row(n) for n in ready(free, have.desired)],
            if_you_have=[have.row(n) for n in if_you_have(free, have.desired)],
            tiles=tiles,
        )

    def group_page(request: Request, session: Session, group: ModuleGroup) -> HTMLResponse:
        """MP11: a group's own page: what others in it build on, each with its add-ons, then
        those on their own, then guests from other groups."""
        have = shown()
        known = have.view.known
        own = members(group, known)
        leads: list[Lead] = []
        alone: list[Row] = []
        order = in_page_order(group, known)
        for at, (n, depth) in enumerate(order):
            if depth:
                over = parent_in_group(n, own, known)
                # an add-on's add-on says so, unless "Comes with" is about to
                said = depth > 1 and (over in have.desired or n in have.desired)
                also = (f"Builds on {have.cards[over].title}",) if said else ()
                leads[-1].add_ons.append(have.row(n, *also))
            elif at + 1 < len(order) and order[at + 1][1]:
                leads.append(Lead(have.row(n), []))
            else:
                alone.append(have.row(n))
        visiting = sorted(guests(group, known), key=lambda n: have.cards[n].title.lower())
        on = sum(n in have.desired for n in own)
        return kit.with_flash(
            request,
            "module_group.html",
            session,
            group=group,
            count=count_words(on, len(own)),
            on=on,
            off=len(own) - on,
            leads=leads,
            alone=alone,
            guests=[have.row(n, f"In {group_of(known[n]).title}") for n in visiting],
        )

    def module_page(request: Request, name: str) -> HTMLResponse:
        return show_module(request, name)

    def show_module(
        request: Request, name: str, problems: tuple[str, ...] = (), status: int = 200
    ) -> HTMLResponse:
        session = kit.admin(request)
        view = overview(kit)
        if name not in view.known:
            return kit.page(
                request,
                "message.html",
                404,
                title="No such module",
                body=f"There's no module called {name} in this Themi.",
            )
        cls = view.known[name]
        card = view.card(name, app.services)
        said = kit.spoken  # F87
        text = guide(cls)
        module = view.built.get(name)
        views = field_views(kit, name, view.draft)

        def cards(names: list[str] | tuple[str, ...]) -> list[Card]:
            return [view.card(n, app.services) for n in names if n in view.known]

        response = kit.with_flash(
            request,
            "module.html",
            session,
            card=card,
            cls=cls,
            guide=render(said(text).replace("$SITE", kit.ctx.base_url)) if text else None,
            fields=[f for f in views if not f.spec.advanced],
            advanced=[f for f in views if f.spec.advanced],
            requires=cards(cls.requires),
            required_by=cards(view.required_by(name)),
            optional=cards(cls.optional),
            improves=cards(view.improves(name)),
            groups=[said(g.description) for g in cls.tool_groups],
            need=cls.needs_accounts,
            linked=module.accounts_linked(app.services) if module is not None else None,
            website=cls.website,
            problems=problems,
            in_list=name in portal().planner(view.draft).desired(),
            metered=any(m.module == name for m in app.services.usage.meters.values()),  # UC5
            **own_parts(cls, session.member, view),  # MP5
            **page_helps(cls, card, view, module),  # MP7
        )
        response.status_code = status
        return response

    def own_parts(cls: type[Module], member: Any, view: Overview) -> dict[str, Any]:
        """MP5: the rest of what configures a module, for its page: the household's settings,
        the admin's own preferences, its pages, and who can use it."""
        store = app.store
        name = cls.name
        planner = portal().planner(view.draft)
        household = (
            model_forms.inputs(cls.household, store.household(cls.household), None)
            if cls.household is not None
            else []
        )
        owned = app.services.owned_by(name)
        sections = []  # ST1: what the model can't describe, as on Settings
        extras: dict[str, Any] = {}
        for section in owned.settings:
            extra = section.values(member) if section.values else {}
            if extra and not any(extra.values()):
                continue
            extras.update(extra)
            sections.append(section.template)
        running = [m for m in app.modules if m.name != name]
        roles = [(role, planner.may_use(role, name)) for role in sorted(planner.roles())]
        return {
            "household_inputs": household,
            "pref_inputs": own_inputs(cls, member),
            "pref_sections": sections,
            **extras,
            "your_rows": linked_rows(cls, cls.preferences, running, CORE_ROWS),
            "household_rows": linked_rows(cls, cls.household, running),
            "own_pages": [m for m in owned.menu if not m.admin_only or member.is_admin],
            "has_pages": bool(owned.menu),
            "is_on": name in view.built,
            "roles": roles,
            "roles_waiting": any(
                role in (view.draft.roles if view.draft else {}) for role, _ in roles
            ),
        }

    def page_helps(
        cls: type[Module], card: Card, view: Overview, module: Module | None
    ) -> dict[str, Any]:
        """MP7: where the module sits (its group and the group's others), the setup
        checklist, and whether it has a Test, with the last one's result."""
        name = cls.name
        known = view.known
        group = group_of(cls)
        neighbours = [
            view.card(n, app.services) for n, _ in in_page_order(group, known) if n != name
        ]
        has_check = cls.check is not Module.check
        last = portal().last_test(card.title) if has_check else None
        desired = set(portal().planner(view.draft).desired())
        in_list = name in desired
        need = cls.needs_accounts
        linked = module.accounts_linked(app.services) if module is not None else None
        steps: list[tuple[str, bool]] = [("Turned on", in_list)]
        if cls.settings is not None and fields(cls.settings):
            steps.append(("Settings filled in", card.badge not in ("needs_settings", "failed")))
        if has_check:
            steps.append(("Tested", bool(last) and last[0].endswith(" worked.")))
        steps.append(
            ("Running (restarted since the last change)", card.badge in ("on", "needs_account"))
        )
        if need is not None:
            steps.append((f"{need.what[:1].upper()}{need.what[1:]} linked", linked is True))
        to_go = []  # MP12: for one that's off, before it's turned on
        if needs_settings(cls):
            to_go.append("Fill in its settings, below.")
        if need is not None:
            to_go.append(f"{need.step.split()[0]} {need.what}, once it's on.")
        return {
            "group": group,
            "takes": to_set_up(cls),
            "to_go": to_go,
            "neighbours": neighbours,
            "has_check": has_check,
            "last_test": last,
            "steps": steps if in_list and not all(done for _, done in steps) else [],
            "desired": desired,
        }

    def own_fields(cls: type[Module], member: Any) -> set[str]:
        """The admin's own settings on a module's page: all it has while it's off."""
        if cls.preferences is None:
            return set()
        try:
            return offered(cls.preferences, app.services, member)
        except Exception:  # a module that's off may not have what its check reads
            return set(cls.preferences.model_fields)

    def own_inputs(cls: type[Module], member: Any) -> list[model_forms.Input]:
        if cls.preferences is None:
            return []
        now = app.store.preferences(member.id, cls.preferences)
        return model_forms.inputs(cls.preferences, now, own_fields(cls, member))

    @router.post("/modules/{name}/household", response_class=HTMLResponse)
    async def save_household(request: Request, name: str) -> Response:
        """MP5: the household's settings for a module, saved now (as on Settings)."""
        session, form = await kit.checked(request, admin=True)
        cls = available_modules().get(name)
        if cls is None or cls.household is None:
            return kit.redirect("/modules", "That module has no household settings.")
        try:
            values = model_forms.parse(cls.household, form, None)
            app.store.save_household(session.member, cls.household, **values)
        except AccountsError as exc:
            return show_module(request, name, (str(exc),), 400)
        return kit.redirect(f"/modules/{name}#household", "Saved.")

    @router.post("/modules/{name}/preferences", response_class=HTMLResponse)
    async def save_preferences(request: Request, name: str) -> Response:
        """MP5: the admin's own preferences for a module, saved now (as on Settings)."""
        session, form = await kit.checked(request, admin=True)
        cls = available_modules().get(name)
        sections = app.services.owned_by(name).settings
        if cls is None or (cls.preferences is None and not sections):
            return kit.redirect("/modules", "That module has no settings of yours.")
        member = session.member
        try:
            with app.db.transaction():
                if cls.preferences is not None:
                    values = model_forms.parse(cls.preferences, form, own_fields(cls, member))
                    app.store.save_preferences(member, member.id, cls.preferences, **values)
                for section in sections:
                    if section.save is not None:
                        section.save(member, form)
        except AccountsError as exc:
            return show_module(request, name, (str(exc),), 400)
        return kit.redirect(f"/modules/{name}#yours", "Saved.")

    @router.post("/modules/{name}/roles", response_class=HTMLResponse)
    async def save_roles(request: Request, name: str) -> Response:
        """MP5: which roles may use a module: into the draft, for themi.toml at the restart."""
        session, form = await kit.checked(request, admin=True)
        known = available_modules()
        if name not in known:
            return kit.redirect("/modules", f"There's no module called {name}.")
        planner = portal().planner()
        before = planner.draft.switches()
        changed = []
        for role in sorted(planner.roles()):
            allowed = form.get(f"role_{role}") == "1"
            if planner.may_use(role, name) != allowed:
                planner.let_use(role, name, allowed)
                changed.append(f"{role} {'may' if allowed else 'may not'}")
        if not changed:
            return kit.redirect(f"/modules/{name}#roles", "Nothing to change.")
        title = known[name].title or name
        what = f"who can use {title}: {', '.join(changed)}"
        portal().save(planner, session.member, what, before)
        return kit.redirect(
            f"/modules/{name}#roles", f"Saved: {what}. It changes when Themi restarts."
        )

    # ----- SP5: changes -------------------------------------------------------------------

    @router.post("/modules/{name}/switch", response_class=HTMLResponse)
    async def switch(request: Request, name: str) -> Response:
        session, form = await kit.checked(request, admin=True)
        known = available_modules()
        if name not in known:
            return kit.redirect("/modules", f"There's no module called {name}.")
        planner = portal().planner()
        on = form.get("to") == "on"
        change = planner.turn_on(name) if on else planner.turn_off(name)
        names = change.on if on else change.off
        if not names:
            if change.kept:
                return kit.redirect(f"/modules/{name}", change.kept[0][1])
            if change.held:  # TP2
                title = known[name].title or name
                return kit.redirect(
                    f"/modules/{name}", f"Private keeps {title} off: {change.held[0][1]}."
                )
            return kit.redirect(f"/modules/{name}", "Nothing to change.")
        extras = offers(name, planner, change) if on else []
        if (len(names) > 1 or change.spare or change.kept or extras) and form.get(
            "confirmed"
        ) != "1":
            view = overview(kit)
            card = view.card(name, app.services)
            return sheet(
                request,
                session,
                view,
                heading=f"Turn {'on' if on else 'off'} {card.title}?",
                action=f"/modules/{name}/switch",
                on=on,
                needed=[n for n in names if n != name],
                subject=card.title,
                offered=[Offer(view.card(n, app.services), "spare", True) for n in change.spare]
                + [Offer(view.card(n, app.services), "add", False, why) for n, why in extras],
                offered_words=(
                    "These build on it or make it better: tick any to turn on as well"
                    if on
                    else "No longer needed: on only for what's going"
                ),
                kept=change.kept,
                button=f"Yes, turn {'them' if len(names) > 1 else 'it'} {'on' if on else 'off'}",
                back=came_from(str(form.get("back", "")), name),
                back_field=str(form.get("back", "")),
            )
        before = planner.draft.switches()
        added = [n for n, _ in extras if form.get(f"add_{n}") == "1"]
        if added:
            change = planner.turn_on_many([name, *added])
            names = change.on
        planner.apply(change)
        spare = [n for n in change.spare if form.get(f"spare_{n}") == "1"]
        if spare:
            planner.apply(planner.turn_off_many(spare))
        titles = [known[n].title or n for n in (*names, *spare)]
        what = f"turned {'on' if on else 'off'} {', '.join(titles)}"
        portal().save(planner, session.member, what, before)
        back = came_from(str(form.get("back", "")), name)
        return kit.redirect(back, f"Saved: {what}. It changes when Themi restarts.")

    def came_from(back: str, name: str) -> str:
        """Where a switch goes back to, from what its form says it was on: its card (MP6), the
        module it was turned on from (MP7), or its own page."""
        where, _, which = back.partition(":")
        if where == "group" and find_group(which) is not None:
            return f"/modules/group/{which}#module-{name}"
        if where == "find" and which:
            return f"/modules?q={quote(which)}#module-{name}"
        if where == "browse":
            return "/modules/browse"  # once it's on, its shelf is without it
        if back in available_modules():
            return f"/modules/{back}#works-with"
        return f"/modules/{name}"

    def offers(name: str, planner: Planner, change: Change) -> list[tuple[str, str]]:
        """MP3: what to offer with `name` turned on, unticked: its add-ons (the modules shown
        under it on the list), then what it does more with (`optional`); none that
        are on, or coming on with it."""
        known = planner.known
        cls = known[name]
        coming = set(planner.desired()) | set(change.on)
        own = members(group_of(cls), known)
        add_ons = [  # shown under it on the list
            n for n in own if parent_in_group(n, own, known) == name and n not in coming
        ]
        better = [n for n in cls.optional if n in known and n not in coming and n not in add_ons]
        add_ons, better = (  # TP4
            [n for n in ns if not planner.why_held(n)] for ns in (add_ons, better)
        )
        by_title = sorted(add_ons, key=lambda n: (known[n].title or n).lower())
        return [(n, "Builds on it") for n in by_title] + [
            (n, "It does more with it") for n in better
        ]

    # ----- MP2: a group at once -------------------------------------------------------------

    def find_group(group_id: str) -> ModuleGroup | None:
        return next(
            (g for g in known_groups(available_modules().values()) if g.id == group_id), None
        )

    @router.get("/modules/group/{group_id}", response_class=HTMLResponse)
    def group_sheet(request: Request, group_id: str, to: str = "") -> Response:
        """MP11: the group's page; with `to`, the sheet for turning it on or off (MP2)."""
        session = kit.admin(request)
        group = find_group(group_id)
        if group is None:
            return kit.redirect("/modules", "There's no such group.")
        if to not in ("on", "off"):
            return group_page(request, session, group)
        view = overview(kit)
        known = view.known
        planner = portal().planner(view.draft)
        desired = set(planner.desired())
        names = members(group, known)
        on = to != "off"
        if on:
            held = {n for n in names if planner.why_held(n)}  # TP4
            ticked = [n for n in starter(group, known) if n not in desired and n not in held]
            picks = [
                Pick(
                    view.card(n, app.services),
                    n in ticked or n in desired,
                    n in desired or n in held,
                    "" if n in held else _note(known[n]),
                )
                for n in names
            ]
            change = planner.turn_on_many(ticked)
            needed = [n for n in change.on if n not in names]
            kept: tuple[tuple[str, str], ...] = ()
            offered: list[Offer] = []
        else:
            ticked = [n for n in names if n in desired]
            picks = [Pick(view.card(n, app.services), True, False) for n in ticked]
            change = planner.turn_off_many(ticked)
            needed = [n for n in change.off if n not in names]
            kept = change.kept
            offered = [Offer(view.card(n, app.services), "spare", True) for n in change.spare]
        if not ticked and not (on and any(not p.fixed for p in picks)):
            words = "is on already" if on else "has nothing on"
            if on and any(planner.why_held(n) for n in names):  # TP4
                words = "has nothing else to turn on while Private is on"
            return kit.redirect(f"/modules/group/{group.id}", f"{group.title} {words}.")
        return sheet(
            request,
            session,
            view,
            heading=f"Turn {'on' if on else 'off'} {group.title}?",
            action=f"/modules/group/{group.id}/switch",
            on=on,
            picks=picks,
            needed=needed,
            offered=offered,
            offered_words="No longer needed: on only for what's going",
            kept=kept,
            button=f"Turn {'on' if on else 'off'} what's ticked",
            back=f"/modules/group/{group.id}",
        )

    @router.post("/modules/group/{group_id}/switch", response_class=HTMLResponse)
    async def group_switch(request: Request, group_id: str) -> Response:
        session, form = await kit.checked(request, admin=True)
        group = find_group(group_id)
        if group is None:
            return kit.redirect("/modules", "There's no such group.")
        known = available_modules()
        planner = portal().planner()
        on = form.get("to") == "on"
        picked = [n for n in members(group, known) if form.get(f"pick_{n}") == "1"]
        change = planner.turn_on_many(picked) if on else planner.turn_off_many(picked)
        names = list(change.on if on else change.off)
        spare = [n for n in change.spare if form.get(f"spare_{n}") == "1"]
        if not names and not spare:
            return kit.redirect(f"/modules/group/{group.id}", "Nothing to change.")
        before = planner.draft.switches()
        planner.apply(change)
        if spare:
            planner.apply(planner.turn_off_many(spare))
        every = [*names, *spare]
        titles = ", ".join(known[n].title or n for n in every)
        count = f"{len(every)} module{'s' if len(every) != 1 else ''}"
        what = f"turned {'on' if on else 'off'} {group.title}: {count} ({titles})"
        portal().save(planner, session.member, what, before)
        return kit.redirect(
            f"/modules/group/{group.id}", f"Saved: {what}. It changes when Themi restarts."
        )

    def sheet(
        request: Request,
        session: Session,
        view: Overview,
        *,
        needed: list[str],
        kept: tuple[tuple[str, str], ...] = (),
        **values: Any,
    ) -> HTMLResponse:
        return kit.with_flash(
            request,
            "module_sheet.html",
            session,
            needed=[view.card(n, app.services) for n in needed],
            kept=[(view.card(n, app.services), why) for n, why in kept],
            **{
                "picks": [],
                "offered": [],
                "offered_words": "",
                "subject": "",
                "back_field": "",
                **values,
            },
        )

    @router.post("/modules/undo-last", response_class=HTMLResponse)
    async def undo_last(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        where = str(form.get("back", ""))  # MP12: the bar is on every Modules page
        if not MODULES_PAGE.fullmatch(where):
            where = "/modules"
        what = portal().undo_last(session.member)
        if what is None:
            return kit.redirect(where, "There's no switch to undo.")
        return kit.redirect(where, f"Undone: {what}.")

    @router.post("/modules/template", response_class=HTMLResponse)
    async def template(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        chosen = str(form.get("template", ""))
        if chosen not in template_packages():
            return kit.redirect("/modules", f"There's no template called {chosen}.")
        if not recently_signed_in(session):
            return kit.redirect("/modules", SIGN_IN_AGAIN)
        planner = portal().planner()
        if chosen == planner.template:
            return kit.redirect("/modules", f"This Themi is on the {chosen} template already.")
        switch = planner.switch_template(chosen)
        if form.get("confirmed") != "1":
            known = available_modules()
            return kit.with_flash(
                request,
                "template_confirm.html",
                session,
                switch=switch,
                title=lambda n: known[n].title or n if n in known else n,
                by_group=template_by_group(switch, known),  # MP7
            )
        planner.use_template(chosen)
        portal().save(planner, session.member, f"switched to the {chosen} template")
        return kit.redirect(
            "/modules", f"Saved: the {chosen} template. It changes when Themi restarts."
        )

    # ----- ST1: every module's server settings, on Settings -----------------------------------

    def show_server(
        request: Request,
        session: Session,
        opened: str = "",
        problems: tuple[str, ...] = (),
        status: int = 200,
    ) -> HTMLResponse:
        """The Settings page's Server tab: a row for each module that's on (or coming on)
        and has any, the same forms as on its own page."""
        view = overview(kit)
        desired = set(portal().planner(view.draft).desired())
        rows = []
        for name, cls in view.known.items():
            if name not in desired or cls.settings is None or not fields(cls.settings):
                continue
            card = view.card(name, app.services)
            views = field_views(kit, name, view.draft)
            has_check = cls.check is not Module.check
            rows.append(
                {
                    "card": card,
                    "fields": [f for f in views if not f.spec.advanced],
                    "advanced": [f for f in views if f.spec.advanced],
                    "has_check": has_check,
                    "last_test": portal().last_test(card.title) if has_check else None,
                    "open": name == opened,
                    "problems": problems if name == opened else (),
                }
            )
        rows.sort(key=lambda r: r["card"].title.lower())
        response = kit.with_flash(request, "settings.html", session, tab="server", server_rows=rows)
        response.status_code = status
        return response

    @router.get("/settings/server", response_class=HTMLResponse)
    def server_page(request: Request, opened: str = Query("", alias="open")) -> HTMLResponse:
        return show_server(request, kit.admin(request), opened)

    def landing(name: str, form: dict[str, Any]) -> str:
        """Where a module's server form goes back to: the page it was on."""
        if form.get("back") == "settings":
            return f"/settings/server?open={name}#{name}"
        return f"/modules/{name}"

    @router.post("/modules/{name}/settings", response_class=HTMLResponse)
    async def save_settings(request: Request, name: str) -> Response:
        session, form = await kit.checked(request, admin=True)
        cls = available_modules().get(name)
        if cls is None or cls.settings is None:
            return kit.redirect("/modules", "That module has no settings.")

        def refused(problems: tuple[str, ...]) -> HTMLResponse:
            if form.get("back") == "settings":
                return show_server(request, session, name, problems, 400)
            return show_module(request, name, problems, 400)

        views = {v.spec.name: v for v in field_views(kit, name, DraftStore(app.db).get())}
        values: dict[str, Any] = {}
        secrets: dict[str, str | None] = {}
        problems: list[str] = []
        for spec in fields(cls.settings):
            view = views[spec.name]
            if view.source == "environment":
                continue  # set on the server: locked here
            raw = str(form.get(spec.name, "")).strip()
            if spec.secret:
                if raw:
                    secrets[spec.name] = raw
                elif form.get(f"clear_{spec.name}") and view.source == "stored":
                    secrets[spec.name] = None
                continue
            if spec.kind == "bool":
                value: Any = form.get(spec.name) in ("on", "1", "yes")
            elif spec.kind == "number" and raw:
                try:
                    value = int(raw) if raw.lstrip("-").isdigit() else float(raw)
                except ValueError:
                    problems.append(f"{spec.label} is a number, not {raw}")
                    continue
            elif spec.kind == "choice" and raw and raw not in spec.choices:
                problems.append(f"{spec.label} is one of {', '.join(spec.choices)}")
                continue
            else:
                value = raw
            current = view.value if view.value is not None else ""
            if value != current:
                if view.metric and spec.measure is not None and isinstance(value, int | float):
                    value = spec.measure.kept(value)
                values[spec.name] = value
        if secrets and not recently_signed_in(session):
            return kit.redirect(landing(name, form), SIGN_IN_AGAIN)
        if problems:
            return refused(tuple(problems))
        try:
            saved = portal().save_settings(name, values, secrets, session.member)
        except PortalError as exc:
            return kit.redirect(landing(name, form), str(exc))
        if saved.problems:
            return refused(saved.problems)
        message = "Saved. It changes when Themi restarts." if saved.changed else "Nothing changed."
        return kit.redirect(landing(name, form), message)

    @router.post("/modules/{name}/test", response_class=HTMLResponse)
    async def test(request: Request, name: str) -> Response:
        session, form = await kit.checked(request, admin=True)
        draft = DraftStore(app.db).get()
        if draft and draft.secrets.get(name) and not recently_signed_in(session):
            return kit.redirect(landing(name, form), SIGN_IN_AGAIN)
        try:
            message = await portal().test(name, session.member)
        except PortalError as exc:
            message = str(exc)
        return kit.redirect(landing(name, form), message)

    @router.post("/modules/{name}/move/{field}", response_class=HTMLResponse)
    async def move(request: Request, name: str, field: str) -> Response:
        """SP8a: a setting from the server's .env copied into Themi."""
        session, form = await kit.checked(request, admin=True)
        cls = available_modules().get(name)
        secret = (
            any(f.name == field and f.secret for f in fields(cls.settings))
            if (cls and cls.settings)
            else False
        )
        if secret and not recently_signed_in(session):
            return kit.redirect(landing(name, form), SIGN_IN_AGAIN)
        try:
            variable = portal().move(name, field, session.member)
        except (PortalError, KeyError) as exc:
            return kit.redirect(landing(name, form), str(exc).strip("'"))
        return kit.redirect(
            landing(name, form),
            f"Copied into Themi. On the server, delete the {variable} line from .env and "
            "restart Themi: it'll use the copy from then on.",
        )

    # ----- SP6: restart and apply ----------------------------------------------------------

    @router.get("/modules/restart", response_class=HTMLResponse)
    def restart_page(request: Request) -> HTMLResponse:
        session = kit.admin(request)
        draft = DraftStore(app.db).get()
        try:
            check = portal().preflight()
            problems = [w for w in check.warnings()]
            broken = ""
        except Exception as exc:  # a config the draft makes that can't even be read
            problems, broken = [], str(exc)
        return kit.with_flash(
            request,
            "restart.html",
            session,
            draft=draft,
            problems=problems,
            broken=broken,
        )

    @router.post("/modules/restart", response_class=HTMLResponse)
    async def restart(request: Request) -> Response:
        session, _ = await kit.checked(request, admin=True)
        started = to_utc_iso(app.services.start_report.made_at)
        try:
            message = await portal().restart(session.member)
        except Exception as exc:
            return kit.redirect("/modules/restart", f"Couldn't restart: {exc}")
        return kit.with_flash(
            request,
            "restarting.html",
            session,
            message=message,
            started=started,
            restarting=app.services.restart is not None,
        )

    @router.get("/modules/restart/status")
    def restart_status(request: Request, since: str = "") -> Response:
        """Polled by the Restarting page: 204 while the same Themi is running, then a
        redirect to the Modules page once a new one has started."""
        kit.admin(request)
        if to_utc_iso(app.services.start_report.made_at) == since:
            return Response(status_code=204)
        return Response(status_code=200, headers={"HX-Redirect": "/modules"})

    @router.post("/modules/last-good", response_class=HTMLResponse)
    async def last_good(request: Request) -> Response:
        session, _ = await kit.checked(request, admin=True)
        if not portal().back_to_last_good(session.member):
            return kit.redirect("/modules", "There's no earlier setup to go back to.")
        return kit.redirect(
            "/modules/restart", "The last working setup is waiting. Restart to go back to it."
        )

    @router.post("/modules/undo", response_class=HTMLResponse)
    async def undo(request: Request) -> Response:
        session, _ = await kit.checked(request, admin=True)
        portal().undo(session.member)
        return kit.redirect("/modules", "The changes waiting for a restart are gone.")

    # Last, so the pages above (/modules/restart) aren't taken for a module's name.
    router.add_api_route(
        "/modules/{name}", module_page, methods=["GET"], response_class=HTMLResponse
    )
    return router
