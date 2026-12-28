"""KM3 (Children Master Plan): the Children group, the stages a child moves through, and what
she may do on her own.

A child is a household member the guardians run (KM1, KM2). Each stage (Baby, Little, School
age, Tween, Teen) is a module of its own in the Children group, built on `StageModule`; a
Themi module exists once, so "one instance per child" is the per-child state kept here: the
stage each child is in. A guardian turns a stage on for her (the page offers the next one
once she's in its age band, and never turns it on alone), only one stage is on per child,
and turning on the next one ends the last.

Grants (`child_grants`) are what she may do alone: see her column on the wall, tick, set her
own reminders, chat, her own calendar, her own account. A grant stays until it's taken back,
with who gave it and when, so the move to an account happens one capability at a time. KB
uses none yet; the table is here so the later stages add rows, not schema.

Modules ask `keys.children`; nothing outside this file reads these tables or the
guardians' (KM2), which the account store keeps.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, ClassVar

from pydantic import Field

from themi import clock
from themi.accounts import Child, InvalidValue, Member, PermissionDenied
from themi.accounts.household import HouseholdSettings
from themi.core.services import Services
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, icons
from themi_home.groups import CHILDREN


@dataclass(frozen=True)
class Stage:
    id: str
    title: str
    from_months: int  # the age band, in whole months: a rough guide, never a deadline
    to_months: int

    @property
    def module(self) -> str:
        return f"children_{self.id}"

    def fits(self, months: int) -> bool:
        return self.from_months <= months < self.to_months


STAGES = (
    Stage("baby", "Baby", 0, 12),
    Stage("little", "Little", 12, 60),
    Stage("school", "School age", 60, 108),
    Stage("tween", "Tween", 108, 156),
    Stage("teen", "Teen", 156, 216),
)
BY_ID = {s.id: s for s in STAGES}

GRANTS = {
    "wall_column": "See her own column on the wall",
    "tick": "Tick things off on her own",
    "own_reminders": "Set her own reminders",
    "chat": "Her own chat with Themi",
    "calendar": "Her own calendar",
    "own_account": "Her own account",
    "safeway_list": "Add what her dinner night needs to the grocery list",  # KT7
}


class ChildrenSettings(HouseholdSettings):
    module: ClassVar[str] = "children"
    row_order: ClassVar[int] = 10
    sibling_sees_column: bool = Field(
        default=True,
        title="Siblings see each other's columns",
        description="From School age, a child's wall column is visible to her brothers and "
        "sisters.",
    )


# EV3: the tool groups each stage's everyday questions use (a tween has her school jobs too)
STAGE_GROUPS: dict[str, set[str]] = {
    "baby": {"baby"},
    "little": {"little"},
    "school": {"school_age"},
    "tween": {"tween", "school_age"},
}


@dataclass(frozen=True)
class StageOn:
    child_id: int
    stage: Stage
    turned_on_by: int | None
    turned_on_at: datetime
    turned_off_at: datetime | None


@dataclass(frozen=True)
class Grant:
    id: int
    child_id: int
    name: str
    given_by: int | None
    given_on: datetime
    taken_back_by: int | None
    taken_back_on: datetime | None

    @property
    def live(self) -> bool:
        return self.taken_back_on is None

    @property
    def words(self) -> str:
        return GRANTS.get(self.name, self.name)


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class Children:
    """The household's children, their guardians, stages and grants (`keys.children`)."""

    def __init__(self, services: Services, loaded: Callable[[str], bool]) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db
        self._loaded = loaded
        # KG3: pages about a child other modules add to her card on /children
        self.links: list[Callable[[Child], list[tuple[str, str]]]] = []
        # KL1: called after a guardian turns a stage on (actor, child id, the stage now, the
        # one before), so the new stage's module can move her settings across
        self.on_turn_on: list[Callable[[Member, int, Stage, Stage | None], None]] = []
        # KS9: what each children's module keeps about a child, as kinds in plain words to
        # her ("your jobs", "when you have soccer"), never the records (`keeps`)
        self.kept: list[tuple[str, Callable[[Child], list[str]]]] = []

        # HH19: whether she's at her other home then (HH18's agreed days); None: she has one home
        self.elsewhere: Callable[[int, datetime], bool] | None = None

    def with_us(self, child_id: int, at: datetime | None = None) -> bool:
        """HH19: whether she's here then. What's said or asked about looking after her waits
        while she isn't; her appointments don't."""
        return self.elsewhere is None or not self.elsewhere(child_id, at or clock.now())

    # ----- what Themi keeps about her (KS9) ------------------------------------------

    def keeps(self, module: str, kinds: Callable[[Child], list[str]]) -> None:
        """A module names the kinds of thing it keeps about a child: `kinds` gives those
        that apply to her now, each a few plain words spoken to her."""
        self.kept.append((module, kinds))

    def keeps_if(self, module: str, words: str, sql: str) -> None:
        """A kind kept when `sql` (with the child's id for its one `?`) finds a row."""
        self.keeps(module, lambda child: [words] if self.db.one(sql, (child.id,)) else [])

    def kept_about(self, child: Child) -> list[tuple[str, str]]:
        """(module, kind) for everything kept about her, in the order modules named them."""
        found: list[tuple[str, str]] = []
        for module, kinds in self.kept:
            for words in kinds(child):
                if (module, words) not in found:
                    found.append((module, words))
        return found

    # ----- who ---------------------------------------------------------------------

    def links_for(self, child: Child) -> list[tuple[str, str]]:
        return [(child.spoken(label), url) for found in self.links for label, url in found(child)]

    def children(self) -> list[Child]:
        return self.store.list_children()

    def get(self, child_id: int) -> Child:
        return self.store.get_child(child_id)

    def by_name(self, name: str) -> Child | None:
        return self.store.child_by_name(name)

    def guardians(self, child_id: int) -> list[Member]:
        return self.store.guardians(child_id)

    def children_of(self, adult_id: int) -> list[Child]:
        return self.store.children_of(adult_id)

    def can_act_for(self, adult_id: int, child_id: int) -> bool:
        return self.store.can_act_for(adult_id, child_id)

    def _require_guardian(self, actor: Member, child_id: int) -> None:
        if not self.can_act_for(actor.id, child_id):
            raise PermissionDenied("only a child's guardians can change that")

    # ----- stages --------------------------------------------------------------------

    def _stage_from_row(self, row: dict[str, Any]) -> StageOn:
        return StageOn(
            child_id=row["child_id"],
            stage=BY_ID[row["stage"]],
            turned_on_by=row["turned_on_by"],
            turned_on_at=datetime.fromisoformat(row["turned_on_at"]),
            turned_off_at=_dt(row["turned_off_at"]),
        )

    def stage(self, child_id: int) -> StageOn | None:
        """The stage that's on for her now, if a guardian has turned one on."""
        row = self.db.one(
            "SELECT * FROM child_stages WHERE child_id = ? AND turned_off_at IS NULL", (child_id,)
        )
        return self._stage_from_row(row) if row else None

    def in_stage(self, child_id: int, stage_id: str) -> bool:
        on = self.stage(child_id)
        return on is not None and on.stage.id == stage_id

    def in_stage_now(self, stage_id: str) -> list[Child]:
        """The children whose stage is `stage_id` (the Baby module's babies)."""
        return [c for c in self.children() if self.in_stage(c.id, stage_id)]

    def named_groups(self, member: Member, text: str) -> set[str]:
        """EV3: a child named in a message brings her stage's tools ("what's Wren got on
        today?"), whatever its other words call for."""
        found: set[str] = set()
        for child in self.children():
            names = "|".join(re.escape(n) for n in (child.name, child.nickname) if n)
            on = self.stage(child.id)
            if on is not None and re.search(rf"\b(?:{names})\b", text, re.IGNORECASE):
                found |= STAGE_GROUPS.get(on.stage.id, set())
        return found

    def stage_history(self, child_id: int) -> list[StageOn]:
        rows = self.db.query(
            "SELECT * FROM child_stages WHERE child_id = ? ORDER BY id", (child_id,)
        )
        return [self._stage_from_row(r) for r in rows]

    def next_stage(self, child_id: int) -> Stage | None:
        """WS11: the stage after hers (the first, before any is on), to say plainly."""
        on = self.stage(child_id)
        after = [s for s in STAGES if on is None or s.from_months > on.stage.from_months]
        return after[0] if after else None

    def offered(self, child: Child, today: date) -> Stage | None:
        """The stage the page offers her: the one her age band says, when its module is
        loaded and it isn't already on. Only offered: a guardian turns it on."""
        months = child.age_months(today)
        fitting = next((s for s in STAGES if s.fits(months)), None)
        if fitting is None or not self._loaded(fitting.module):
            return None
        return None if self.in_stage(child.id, fitting.id) else fitting

    def turn_on(self, actor: Member, child_id: int, stage_id: str) -> StageOn:
        """A guardian turns a stage on for her; the stage she was in ends."""
        self._require_guardian(actor, child_id)
        stage = BY_ID.get(stage_id)
        if stage is None:
            raise InvalidValue(f"there's no {stage_id!r} stage")
        if not self._loaded(stage.module):
            raise InvalidValue(f"the {stage.title} module isn't turned on")
        if self.in_stage(child_id, stage_id):
            on = self.stage(child_id)
            assert on is not None
            return on
        before = self.stage(child_id)
        now = clock.now().isoformat()
        with self.db.transaction():
            self.db.execute(
                "UPDATE child_stages SET turned_off_at = ? "
                "WHERE child_id = ? AND turned_off_at IS NULL",
                (now, child_id),
            )
            self.db.execute(
                "INSERT INTO child_stages (child_id, stage, turned_on_by, turned_on_at) "
                "VALUES (?, ?, ?, ?)",
                (child_id, stage_id, actor.id, now),
            )
        on = self.stage(child_id)
        assert on is not None
        for moved in self.on_turn_on:
            moved(actor, child_id, stage, before.stage if before else None)
        return on

    # ----- grants ----------------------------------------------------------------------

    def _grant_from_row(self, row: dict[str, Any]) -> Grant:
        given_on = datetime.fromisoformat(row["given_on"])
        return Grant(
            id=row["id"],
            child_id=row["child_id"],
            name=row["grant_name"],
            given_by=row["given_by"],
            given_on=given_on,
            taken_back_by=row["taken_back_by"],
            taken_back_on=_dt(row["taken_back_on"]),
        )

    def grants(self, child_id: int) -> list[Grant]:
        """What she may do on her own now."""
        rows = self.db.query(
            "SELECT * FROM child_grants WHERE child_id = ? AND taken_back_on IS NULL ORDER BY id",
            (child_id,),
        )
        return [self._grant_from_row(r) for r in rows]

    def has_grant(self, child_id: int, name: str) -> bool:
        return any(g.name == name for g in self.grants(child_id))

    def grant_history(self, child_id: int) -> list[Grant]:
        rows = self.db.query(
            "SELECT * FROM child_grants WHERE child_id = ? ORDER BY id", (child_id,)
        )
        return [self._grant_from_row(r) for r in rows]

    def give(self, actor: Member, child_id: int, name: str) -> Grant:
        self._require_guardian(actor, child_id)
        if name not in GRANTS:
            raise InvalidValue(f"there's no {name!r} grant")
        if not self.has_grant(child_id, name):
            self.db.execute(
                "INSERT INTO child_grants (child_id, grant_name, given_by, given_on) "
                "VALUES (?, ?, ?, ?)",
                (child_id, name, actor.id, clock.now().isoformat()),
            )
        return next(g for g in self.grants(child_id) if g.name == name)

    def take_back(self, actor: Member, child_id: int, name: str) -> None:
        """A guardian ends a grant (from the Tween stage, the child asks for it back too)."""
        self._require_guardian(actor, child_id)
        self.db.execute(
            "UPDATE child_grants SET taken_back_by = ?, taken_back_on = ? "
            "WHERE child_id = ? AND grant_name = ? AND taken_back_on IS NULL",
            (actor.id, clock.now().isoformat(), child_id, name),
        )


# The stages' modules, and what goes across them: their settings are linked on Children
STAGE_MODULES = (
    "children_baby",
    "children_little",
    "children_milestones",
    "children_school",
    "children_tween",
)


class StageModule(Module):
    """KM3: the shared base of the stage modules (`children_baby` first). Each sets `stage`;
    its features act only for the children whose stage it is (`Children.in_stage_now`)."""

    stage: ClassVar[str] = ""
    group = CHILDREN
    requires = ("children",)


class ChildrenModule(Module):
    """KM3: the household's children: guardians, stages and grants, for the stage modules."""

    name = "children"
    title = "Children"
    group = CHILDREN
    icon = icons.CHILDREN
    summary = "Keeps each child's stage and what she may do on her own, for the stage modules."
    outside = STAYS_HOME
    aliases = ("child", "children", "kids", "baby", "daughter", "son")
    household = ChildrenSettings
    migrations = Path(__file__).parent / "children_schema"
    ownership = own.tables(  # MG1
        {
            "child_grants": own.HOUSEHOLD,
            "child_stages": own.HOUSEHOLD,
        }
    )

    def install(self, ctx: ModuleContext) -> None:
        from themi.modules.web import MenuEntry
        from themi_home.web import children_pages

        children = ctx.provide(Children(ctx.services, ctx.has))
        children.keeps(
            "children", lambda child: ["your name and birthday", "who your grown-ups are"]
        )
        ctx.services.text_group_sources.append(children.named_groups)  # EV3
        store = ctx.services.store
        ctx.web(
            children_pages.routes,
            MenuEntry(  # the page is the core's (KM2); it's a guardian's to open
                "/children",
                "Children",
                "Each child's stage, pages and guardians",
                10,
                icons.CHILDREN,
                settings_of=STAGE_MODULES,
                shown=lambda member: bool(store.children_of(member.id)),
            ),
        )
