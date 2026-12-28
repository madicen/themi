"""KT1 (Children: Tween Plan): the Tween stage, from nine to thirteen, and privacy scopes.

From nine she starts running parts of her own day with Themi, and a few things become hers
alone. Everything from the School age stage carries on (her jobs, her column, talking at the
wall, her reminders, school email, activities, her recipe night): the School module serves
both stages, and its household settings are the same ones, so there's nothing to move.

Privacy scopes. Each thing she makes has one: "just me", "me and my parents" or "the family"
(`privacy_scope` on the row), from her choice for its kind, with the defaults from the plan's
mock (reminders and her chat just her; lists and jobs the family; her calendar with her
parents). Every read path keeps to it:

- the wall is the family's view: only "family" things are there;
- her parents' views (their chat's `child_today`) add "me and my parents";
- "just me" is hers alone: her parents don't see the items, a count of them, or that any
  exist. Nothing says "1 private reminder".

The only exceptions are the safety ones (KT5's late "I'm here", and KT4's safety signals once
they're built). Both are on her privacy page in the same words, with the log of every safety
note sent. A School age child's things are all "family", as before.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import ClassVar

from pydantic import Field

from themi import clock
from themi.accounts import Child, InvalidValue
from themi.accounts.household import HouseholdSettings
from themi.channels.kinds import MessageKind
from themi.core.services import Services
from themi.core.tools import ToolGroup
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, ModuleContext, Said, icons
from themi_home import keys
from themi_home.children import Children, StageModule
from themi_home.privacy_scope import FAMILY, JUST_ME, SCOPES, WITH_PARENTS

STAGE = "tween"
SCOPE_WORDS = {JUST_ME: "Just me", WITH_PARENTS: "With parents", FAMILY: "Family"}
# Each kind she keeps, its label on her page and its default (the plan's mock)
KINDS: dict[str, tuple[str, str]] = {
    "reminders": ("My reminders", JUST_ME),
    "lists": ("My lists", FAMILY),
    "jobs": ("My jobs", FAMILY),
    "calendar": ("My calendar", WITH_PARENTS),
    "chat": ("My chat with Themi", JUST_ME),
    "projects": ("My projects", FAMILY),  # KT6 (not in the mock: like her lists)
    "money": ("My savings jar", WITH_PARENTS),  # KT8, when the family gives an allowance
}
# The two fixed rows, in the same words on her page (the safety exceptions)
FIXED = (
    ("Trips on my own", "Me and my parents, for safety"),
    ("Health and doses", "My parents keep these until I'm 13"),
)
SAFETY_WORDS = (
    "If a walk on your own is late, one of your parents hears, so they can check you're okay. "
    "That's the only time Themi tells them about a trip."
)


@dataclass(frozen=True)
class SafetyNote:
    id: int
    child_id: int
    what: str  # "A walk to Priya's was late"
    sent_to: str  # "Erin"
    at: datetime


class TweenPrivacy:
    """KT1 (`keys.tween_privacy`): her choices, and the safety log."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.db = services.store.db

    @property
    def children(self) -> Children:
        return self.services.get(keys.children)

    def is_tween(self, child_id: int) -> bool:
        return self.children.in_stage(child_id, STAGE)

    def scope_for(self, child_id: int, kind: str) -> str:
        """The scope a new thing of `kind` she makes gets: her choice, else the default; a
        School age child's are the family's, as before."""
        if kind not in KINDS or not self.is_tween(child_id):
            return FAMILY
        row = self.db.one(
            "SELECT scope FROM child_privacy WHERE child_id = ? AND kind = ?", (child_id, kind)
        )
        return row["scope"] if row is not None else KINDS[kind][1]

    def choices(self, child_id: int) -> list[tuple[str, str, str]]:
        """(kind, label, scope) for her page."""
        allowance = self.services.store.household(TweenSettings).allowance
        return [
            (k, label, self.scope_for(child_id, k))
            for k, (label, _) in KINDS.items()
            if k != "money" or allowance  # KT8: no jar without an allowance
        ]

    def choose(self, child: Child, kind: str, scope: str) -> None:
        """Her choice for a kind. It applies to what she makes from now on, and to what
        she's kept of that kind already."""
        if kind not in KINDS or scope not in SCOPES:
            raise InvalidValue("That isn't a choice on this page.")
        if not self.is_tween(child.id):
            raise InvalidValue("Privacy choices start at the Tween stage.")
        self.db.execute(
            "INSERT INTO child_privacy (child_id, kind, scope, set_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (child_id, kind) DO UPDATE SET scope = excluded.scope, "
            "set_at = excluded.set_at",
            (child.id, kind, scope, to_utc_iso(clock.now())),
        )
        for table in TABLES.get(kind, ()):
            self.db.execute(
                f"UPDATE {table} SET privacy_scope = ? WHERE child_id = ?", (scope, child.id)
            )

    # ----- the safety log ------------------------------------------------------------------

    def log_safety(self, child_id: int, what: str, sent_to: str) -> None:
        self.db.execute(
            "INSERT INTO child_safety_notes (child_id, what, sent_to, at) VALUES (?, ?, ?, ?)",
            (child_id, what, sent_to, to_utc_iso(clock.now())),
        )

    def safety_log(self, child_id: int) -> list[SafetyNote]:
        return [
            SafetyNote(r["id"], r["child_id"], r["what"], r["sent_to"],
                       datetime.fromisoformat(r["at"]))
            for r in self.db.query(
                "SELECT * FROM child_safety_notes WHERE child_id = ? ORDER BY at DESC, id DESC",
                (child_id,),
            )
        ]  # fmt: skip


# The tables of things she makes, by kind: a new choice re-scopes them (KT2 adds lists)
TABLES: dict[str, tuple[str, ...]] = {
    "reminders": ("child_reminders",),
    "jobs": ("child_day_picks",),
    "lists": ("child_lists",),  # KT2: its items keep the list's scope
    "projects": ("child_projects",),  # KT6: its steps keep the project's scope
    "money": ("child_money",),  # KT8
}


class TweenSettings(HouseholdSettings):
    """KT5: how long after she planned to be there a parent hears."""

    module: ClassVar[str] = "children_tween"
    row_order: ClassVar[int] = 70
    trip_grace_minutes: int = Field(
        default=15,
        ge=0,
        le=120,
        title="Grace before a late “I'm here”",
        description="Minutes after she planned to be there before one of you hears that her "
        "“I'm here” hasn't come.",
    )
    allowance: bool = Field(
        default=False,
        title="The family gives an allowance",
        description="Off to start. With it on, she can keep a savings jar at the wall, with a "
        "goal she sets. It's never tied to her jobs.",
    )


TWEEN = ToolGroup(
    name="tween",
    description="a tween child's walk or ride alone, with an \"I'm here\" tap",
    words=(
        "walk(?:ing)? (?:to|home)|on (?:her|his|their) own|"
        "by (?:herself|himself|themsel(?:f|ves))|i'?m here|there by|home by"
    ),
    examples=(
        "Wren's walking to Priya's after school, there by 4",
        "She's walking home from school today, home by 3:30",
        "Theo is biking to the library, there by 2:15",
        "He's going to Maya's on his own, there by 5",
        "Wren's walking to the park with friends, there by 3",
        "She'll walk home after practice, home by 6",
        "Theo's biking to Sam's on his own, there by 4:30",
        "They're walking to the store by themselves, there by 11",
        "Wren walks to school on their own tomorrow, there by 8",
        "She's walking home from the bus stop, home by 4",
    ),
    tools=("child_trip",),
    order=119,
)


class TweenModule(StageModule):
    """KT1: nine to thirteen: her own things, and who sees them."""

    name = "children_tween"
    stage = STAGE
    title = "Tween"
    icon = icons.PHONE
    summary = "From nine to thirteen: her own reminders and things only she can see."
    outside = STAYS_HOME
    sample = (
        Said("make a list called camping, just for me", me=True),
        Said("Okay. Your camping list is ready. Say what to add."),
        Said("add a flashlight to my camping list", me=True),
        Said("Added a flashlight to your camping list."),
    )
    aliases = ("tween", "preteen", "her privacy")
    requires = ("children", "children_school")  # her jobs and her column carry on
    migrations = Path(__file__).parent / "children_tween_schema"
    ownership = own.tables(
        {
            "child_privacy": own.member("child_id"),
            "child_safety_notes": own.member("child_id"),
            "child_lists": own.member("child_id"),  # KT2
            "child_list_items": own.member_via("child_lists", "list_id"),
            "child_trips": own.member("child_id"),  # KT5
            "child_projects": own.member("child_id"),  # KT6
            "child_project_steps": own.member_via("child_projects", "project_id"),
            "child_dinner_picks": own.member("child_id"),  # KT7
            "child_money": own.member("child_id"),  # KT8
        }
    )
    household = TweenSettings
    tool_groups = (TWEEN,)
    message_kinds = (
        MessageKind("child.trip_late", "neither"),
    )  # KT5: a late "I'm here", to a parent

    def install(self, ctx: ModuleContext) -> None:
        privacy = ctx.provide(TweenPrivacy(ctx.services))
        from themi_home.tween_money import any_saved

        db = ctx.services.store.db  # HH12: a jar counts in the household's currency
        ctx.services.store.money_kept.append(lambda: any_saved(db))
        school = ctx.services.maybe(keys.school_jobs)
        if school is not None:
            school.privacy = privacy
            from themi_home.tween_lists import HerLists

            school.lists = HerLists(school)  # KT2: her own lists, by voice
            from themi_home.tween_projects import HerProjects
            from themi_home.tween_trips import BUTTON, Trips, child_trip

            school.projects = HerProjects(school)  # KT6: her projects in steps
            from themi_home.tween_dinner import DinnerNight

            school.dinner = DinnerNight(school)  # KT7: her dinner night
            from themi_home.tween_money import SavingsJar

            school.money = SavingsJar(school)  # KT8: her savings jar, with an allowance

            school.trips = Trips(school)  # KT5: on her own, with an "I'm here" tap
            if school.talk is not None:
                school.talk.intents.insert(1, school.lists.intent)
                school.talk.intents.insert(1, school.trips.intent)
                school.talk.intents.insert(1, school.projects.intent)
                school.talk.intents.insert(1, school.dinner.intent)
                school.talk.intents.insert(1, school.money.intent)
            ctx.button(BUTTON, school.trips.on_button)
            ctx.periodic("tween.trips", timedelta(minutes=5), school.trips.check_late)
            ctx.tool(child_trip)
        children = ctx.services.maybe(keys.children)
        if children is not None:  # KS9's registry, read by her privacy page
            children.keeps_if(
                self.name, "your walks on your own",
                "SELECT 1 FROM child_trips WHERE child_id = ? LIMIT 1",
            )  # fmt: skip
            children.keeps_if(
                self.name, "your projects",
                "SELECT 1 FROM child_projects WHERE child_id = ? LIMIT 1",
            )  # fmt: skip
            children.keeps_if(
                self.name, "your dinner night picks",
                "SELECT 1 FROM child_dinner_picks WHERE child_id = ? LIMIT 1",
            )  # fmt: skip
            children.keeps_if(
                self.name, "your savings jar",
                "SELECT 1 FROM child_money WHERE child_id = ? LIMIT 1",
            )  # fmt: skip
            children.keeps_if(
                self.name, "your lists",
                "SELECT 1 FROM child_lists WHERE child_id = ? LIMIT 1",
            )  # fmt: skip
            children.keeps_if(
                self.name, "the safety notes sent about you",
                "SELECT 1 FROM child_safety_notes WHERE child_id = ? LIMIT 1",
            )  # fmt: skip
