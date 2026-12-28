"""KL1 (Children: Little Plan): the Little stage, from one to five. She joins the family's
work: Themi shows the parents the moments to bring her in, and gives her pictures, not lists.

This file is the stage module and the help library (`children_help`): for each family chore,
ways a child could help at her age ("She could match the socks"), seeded in the spirit of
*Hunt, Gather, Parent* (real tasks, beside an adult, slowly and messily, with no reward) and
editable by the parents. It holds no personal data.

Left out on purpose (the plan's "What Themi won't do at this age"): no chore list of her
own, no stars, stickers, points or streaks, no talking to her unasked, no behaviour logs, no
nagging and no screen time. The module page says so in its guide, as a statement rather
than a setting.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, ClassVar

from pydantic import Field, field_validator

from themi import clock
from themi.accounts import InvalidValue, Member, PermissionDenied
from themi.accounts.household import HouseholdSettings
from themi.accounts.spoken import shared, spoken
from themi.channels.kinds import COMPANY, MessageKind
from themi.core.services import Services
from themi.core.tools import ToolGroup
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, ModuleContext, Said, icons
from themi_home import keys
from themi_home.baby import BabySettings
from themi_home.children import Children, Stage, StageModule

STAGE = "little"
# The Little stage's pages, linked from her card on /children (KL1, KL3, KL6, KL8)
PAGES = (
    ("Ways she can help", "/children/help"),
    ("Picture routines", "/children/routines"),
    ("Daycare", "/children/daycare"),
    ("Calm stories", "/children/stories"),
)

# (pattern, from months, to months, how she could help). A pattern is the words a chore's
# title is matched by, any of them; the ages are a guide (12 to 60 is the whole stage).
SEED: tuple[tuple[str, int, int, str], ...] = (
    ("laundry, socks", 18, 48, "She could match the socks."),
    ("laundry", 12, 24, "She could put things in the washer, one at a time."),
    ("laundry", 30, 60, "She could fold the washcloths and small towels."),
    ("laundry, put away", 24, 60, "She could carry her own clothes to her room."),
    ("towels", 24, 60, "She could fold the hand towels."),
    ("dishwasher, dishes", 12, 30, "She could hand you the spoons."),
    ("dishwasher, dishes", 30, 60, "She could put away the plastic cups and spoons."),
    ("dishes, wash up", 36, 60, "She could wash the plastic things at the sink beside you."),
    ("table, dinner", 24, 48, "She could put the napkins on the table."),
    ("table, dinner", 48, 60, "She could set the forks and spoons out."),
    ("cook, dinner, lunch, breakfast", 18, 36, "She could wash the vegetables in a bowl."),
    ("cook, dinner, lunch, breakfast", 30, 60, "She could stir, or pour what's measured."),
    ("bake, baking", 24, 60, "She could pour in what you've measured and stir."),
    ("groceries, unpack, shopping", 18, 48, "She could carry the light bags in."),
    ("groceries, unpack, shopping", 30, 60, "She could put the fruit in the bowl."),
    ("feed the cats, cat food, feeder", 18, 60, "She could pour the scoop of food in."),
    ("bird seed, birds, feeder", 18, 60, "She could pour the bird seed."),
    ("plants, water the", 18, 60, "She could water them with a small cup."),
    ("trash, bins", 18, 48, "She could carry the bin lid."),
    ("trash, bins, recycling", 36, 60, "She could take the small bin to the big one with you."),
    ("recycling", 24, 60, "She could sort the paper from the cans."),
    ("sweep, broom", 24, 60, "She could hold the dustpan."),
    ("vacuum", 30, 60, "She could pick up the toys first so it can go."),
    ("vacuum, robot", 24, 60, "She could press the start button."),
    ("tidy, toys, pick up", 12, 36, "She could put the blocks back in their box."),
    ("tidy, toys, pick up", 36, 60, "She could tidy one corner while you do the rest."),
    ("bed, sheets", 30, 60, "She could put the pillows back on."),
    ("bed, sheets", 18, 30, "She could pull the blanket up with you."),
    ("mail, post", 24, 60, "She could carry the mail in."),
    ("wipe, counters, clean", 24, 60, "She could wipe the low table with a damp cloth."),
    ("windows, glass", 36, 60, "She could spray and wipe the low glass."),
    ("car, wash the car", 30, 60, "She could rinse the wheels with the hose."),
    ("garden, yard, weeds", 30, 60, "She could put the weeds in the bucket."),
    ("leaves, rake", 24, 60, "She could jump them into the bag."),
    ("shoes, door", 18, 48, "She could put the shoes in pairs."),
    ("pack, bag, lunch", 36, 60, "She could put her snack in the bag."),
    ("bath, tub", 24, 60, "She could put the bath toys in their basket."),
    ("litter", 36, 60, "She could hold the bag open."),
    ("pets, dog, walk", 30, 60, "She could hold the leash with you."),
    ("fridge, leftovers", 36, 60, "She could hand you what's going in."),
    # KS1: from five, the family's real jobs she could own (School Age Plan); the ages say
    # when one is hers to choose
    ("birds, bird feeder, feeder", 60, 216, "She could fill the feeder and feed the birds."),
    ("table, dinner", 60, 216, "She could set the table for everyone."),
    ("plants, water the", 60, 216, "She could water the plants."),
    ("bins, trash, garbage", 60, 108, "With a grown-up: she could wheel the small bin out."),
    ("bins, trash, garbage", 108, 216, "She could take the bins out."),
    ("recycling", 60, 216, "She could sort the recycling."),
    ("cage, bird cage", 108, 216, "She could clean the bird cage."),
    ("dishwasher", 60, 216, "She could empty the dishwasher."),
    ("towels", 60, 216, "She could fold the towels."),
    ("laundry, put away", 60, 216, "She could put her own clean clothes away."),
    ("cat, feed the cat, dog, feed the dog", 60, 216, "She could feed the pets."),
    ("vacuum", 84, 216, "She could vacuum a room."),
    ("bed, sheets", 60, 216, "She could make her own bed."),
    ("mail, post", 60, 216, "She could bring the mail in."),
    ("leaves, rake", 60, 216, "She could rake the leaves."),
    ("groceries, unpack", 60, 216, "She could put the groceries away."),
    (
        "cook, dinner, lunch, breakfast",
        72,
        216,
        "With a grown-up: she could wash and cut soft vegetables.",
    ),
    # KT2: real house jobs from nine (the Tween stage)
    ("washer, wash, laundry", 108, 216, "She could run a load of laundry, start to finish."),
    (
        "weekly clean, bathroom, clean the bathroom",
        108,
        216,
        "She could do the weekly clean of the bathroom sink, mirror and floor.",
    ),
    ("dishes, wash up", 108, 216, "She could wash the dishes."),
    ("cook, dinner", 108, 216, "She could cook a simple dinner, with you nearby."),
)


@dataclass(frozen=True)
class HelpEntry:
    id: int
    pattern: str
    from_months: int
    to_months: int
    line: str

    @property
    def words(self) -> tuple[str, ...]:
        return tuple(w for w in (p.strip().casefold() for p in self.pattern.split(",")) if w)

    def fits(self, months: int) -> bool:
        return self.from_months <= months < self.to_months

    def matches(self, title: str) -> bool:
        """Whether a chore's title holds any of the pattern's words or phrases, whole."""
        said = f" {' '.join(_plain(title).split())} "
        return any(f" {w} " in said for w in self.words)

    @property
    def ages(self) -> str:
        return f"{age_words(self.from_months)} to {age_words(self.to_months)}"


def _plain(text: str) -> str:
    return "".join(c if c.isalnum() else " " for c in text.casefold())


def age_words(months: int) -> str:
    if months % 12 == 0:
        return f"{months // 12}"
    return f"{months // 12}½" if months % 12 == 6 else f"{months} months"


def months_from_words(words: str) -> int:
    """'2', '2½', '2.5', '30 months' as months."""
    said = " ".join(words.casefold().replace("½", ".5").split())
    try:
        if said.endswith(("months", "month", "m")):
            return int(said.rstrip("months").strip())
        return round(float(said.removesuffix("years").removesuffix("year").strip()) * 12)
    except ValueError as exc:
        raise InvalidValue(f"{words!r} isn't an age (say 2, 2½ or 30 months)") from exc


LITTLE = ToolGroup(  # KL6
    name="little",
    description=(
        "a small child's daycare (swapping drop-off or pick-up, a sick day at home) and calm "
        "stories that rehearse a hard moment"
    ),
    words=(
        "daycare|day care|preschool|nursery|drop-?off|pick-?up|pick (?:her|him|them) up|"
        "drop (?:her|him|them) off|home sick|sick today|stay(?:ing)? home|can'?t go in|"
        "\\bstor(?:y|ies)\\b|keep it"
    ),
    examples=(
        "Can you do pick-up tomorrow?",
        "I'll take him to daycare tomorrow",
        "Theo's off school with a fever",
        "They can't go to daycare tomorrow, they have a fever",
        "Could you drop her off on Thursday?",
        "I'll do both drop-off and pick-up Friday",
        "Swap pick-up with me tomorrow",
        "She's staying home today, she threw up",
        "No daycare for Theo tomorrow, he's sick",
        "My husband's doing drop-off tomorrow instead of me",
        "Can you pick him up today? I'm stuck at work",
        "Wren has a cold, keeping them home from preschool",
        "Write Theo a story about leaving the park",
        "Can you make a calm story about a new babysitter?",
        "A little story about taking turns with toys, please",
        "That story's lovely, keep it",
    ),
    tools=("daycare_swap", "child_sick_day", "calm_story"),
    order=117,
)


class LittleSettings(HouseholdSettings):
    """KL1: what carries over from the Baby stage (KL5, KL6 and KL2 add their own)."""

    module: ClassVar[str] = "children_little"
    row_order: ClassVar[int] = 40
    contacts: tuple[str, ...] = Field(
        default=(),
        title="Who to call",
        description="A line each: 'Robin (555) 010-2231', 'Pediatrician after hours ...'.",
    )
    allergies: str = Field(default="", title="Allergies", description="As her doctor told you.")
    ready_minutes: int = Field(
        default=0,
        ge=0,
        le=45,
        title="Time to get her ready",
        description="Shoes, the car seat, the bag: minutes before leaving. 0: by her age "
        "(about 10 under three, 8 at three, 5 at four).",
    )
    her_events: tuple[str, ...] = Field(
        default=(),
        title="Her events",
        description="Words in an event's title that mean she's going ('daycare', 'swim'). An "
        "event that names her counts anyway.",
    )
    daycare_place: str = Field(
        default="",
        title="Daycare's address",
        description="Where drop-off and pick-up are, for their leave times.",
    )
    daycare_bag: tuple[str, ...] = Field(
        default=(),
        title="Daycare bag",
        description="What goes in her bag, one a line; sent the evening before to whoever "
        "drops her off.",
    )
    cues: bool = Field(
        default=True,
        title="Bring-her-in cues",
        description="At most two a day: a chore of yours she could join, with how, at her age.",
    )

    @field_validator("contacts")
    @classmethod
    def _tidy(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(" ".join(v.split()) for v in value if v.strip())


class HelpLibrary:
    """KL1: the help library (`keys.help_library`)."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db

    @property
    def children(self) -> Children:
        return self.services.get(keys.children)

    # ----- reading -----------------------------------------------------------------------

    def _seed(self) -> None:
        if self.db.one("SELECT 1 FROM children_help_seeded"):
            return
        now = clock.now().isoformat()
        with self.db.transaction():
            for pattern, start, end, line in SEED:
                self._insert(pattern, start, end, line, now)
            self.db.execute(
                "INSERT INTO children_help_seeded (id, seeded_at) VALUES (1, ?)", (now,)
            )

    def _insert(self, pattern: str, start: int, end: int, line: str, now: str) -> None:
        self.db.execute(
            "INSERT INTO children_help (pattern, from_months, to_months, line, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (pattern, start, end, line, now, now),
        )

    def entries(self) -> list[HelpEntry]:
        self._seed()
        rows = self.db.query("SELECT * FROM children_help ORDER BY pattern, from_months, id")
        return [_entry(r) for r in rows]

    def shown(self, entry: HelpEntry) -> str:
        """F87: its line on the library's page, in the household's children's pronouns."""
        return spoken(entry.line, shared(self.store.list_children()))

    def for_chore(self, title: str, months: int) -> list[HelpEntry]:
        """The ways she could help with this chore at her age, best fit first (the entry
        whose ages sit closest around hers)."""
        found = [e for e in self.entries() if e.fits(months) and e.matches(title)]
        return sorted(found, key=lambda e: (e.to_months - e.from_months, e.id))

    # ----- the parents edit it ---------------------------------------------------------

    def may_edit(self, member: Member) -> bool:
        return member.is_admin or bool(self.children.children_of(member.id))

    def _require(self, member: Member) -> None:
        if not self.may_edit(member):
            raise PermissionDenied("only a parent can change the help library")

    @staticmethod
    def _checked(pattern: str, start: int, end: int, line: str) -> tuple[str, int, int, str]:
        pattern = ", ".join(w for w in (p.strip() for p in pattern.split(",")) if w)
        line = " ".join(line.split())
        if not pattern:
            raise InvalidValue("Say which chores it's for (a word from their names).")
        if not line:
            raise InvalidValue("Say how a child could help.")
        if not 0 <= start < end <= 216:
            raise InvalidValue("The ages run from the younger to the older.")
        return pattern, start, end, line

    def add(self, member: Member, pattern: str, start: int, end: int, line: str) -> HelpEntry:
        self._require(member)
        self._seed()
        checked = self._checked(pattern, start, end, line)
        self._insert(*checked, clock.now().isoformat())
        row = self.db.one("SELECT * FROM children_help ORDER BY id DESC LIMIT 1")
        assert row is not None
        return _entry(row)

    def change(
        self, member: Member, entry_id: int, pattern: str, start: int, end: int, line: str
    ) -> None:
        self._require(member)
        pattern, start, end, line = self._checked(pattern, start, end, line)
        kept = next((e for e in self.entries() if e.id == entry_id), None)
        if kept is not None and line == self.shown(kept):
            line = kept.line  # F87: saved as the page showed it: not their own wording
        self.db.execute(
            "UPDATE children_help SET pattern = ?, from_months = ?, to_months = ?, line = ?, "
            "updated_at = ? WHERE id = ?",
            (pattern, start, end, line, clock.now().isoformat(), entry_id),
        )

    def remove(self, member: Member, entry_id: int) -> None:
        self._require(member)
        self.db.execute("DELETE FROM children_help WHERE id = ?", (entry_id,))

    def put_back(self, member: Member) -> None:
        """The starting list again, in place of what's there."""
        self._require(member)
        with self.db.transaction():
            self.db.execute("DELETE FROM children_help")
            self.db.execute("DELETE FROM children_help_seeded")
        self._seed()


def _entry(row: dict[str, Any]) -> HelpEntry:
    return HelpEntry(
        id=row["id"],
        pattern=row["pattern"],
        from_months=row["from_months"],
        to_months=row["to_months"],
        line=row["line"],
    )


def move_settings_across(services: Services) -> Any:
    """KL1: turning Little on carries over what the Baby settings hold that still applies
    (who to call, allergies), where Little's are still empty."""

    def moved(actor: Member, child_id: int, stage: Stage, before: Stage | None) -> None:
        if stage.id != STAGE or before is None or before.id != "baby":
            return
        store = services.store
        baby = store.household(BabySettings)
        little = store.household(LittleSettings)
        if baby.contacts and not little.contacts:
            store.set_household_value(LittleSettings.module, "contacts", list(baby.contacts))
        if baby.allergies and not little.allergies:
            store.set_household_value(LittleSettings.module, "allergies", baby.allergies)

    return moved


class LittleModule(StageModule):
    """KL1: one to five, for the parents: the moments to bring her in."""

    name = "children_little"
    actions = ("daycare",)
    own_screen_only = ("daycare",)  # CH4
    stage = STAGE
    title = "Little"
    icon = icons.BLOCKS
    summary = (
        "From one to five: the moments to bring her into the family's work, and picture "
        "routines on the wall."
    )
    outside = STAYS_HOME
    sample = (
        Said("Set the table at 5:30. Wren could put the napkins on the table."),
        Said("sweet, we'll try it", me=True),
    )
    aliases = ("toddler", "little", "preschool", "help library", "bring her in")
    migrations = Path(__file__).parent / "children_little_schema"
    ownership = own.tables(  # MG1
        {
            "children_help": own.HOUSEHOLD,
            "children_help_seeded": own.HOUSEHOLD,
            "little_calm_stories": own.HOUSEHOLD,
            "little_cue_restarts": own.HOUSEHOLD,
            "little_cues": own.HOUSEHOLD,
            "little_daycare_days": own.HOUSEHOLD,
            "little_daycare_week": own.HOUSEHOLD,
            "little_helped": own.HOUSEHOLD,
            "little_kid_steps": own.HOUSEHOLD,
            "little_routines": own.HOUSEHOLD,
            "little_step_pictures": own.HOUSEHOLD,
        }
    )
    household = LittleSettings
    # KL5: travel installed first, so her time joins the leave times; HH19: a routine that waits
    optional = ("travel", "routines")
    # KL2, KL6: whether she's brought in, her bag, a sick day's offer
    message_kinds = (
        MessageKind("child.cue", "neither", held_by=(*COMPANY, "burnout", "trip")),
        MessageKind("child.daycare_bag", "neither"),
        MessageKind("child.sick_day", "neither"),
    )
    tool_groups = (LITTLE,)

    def install(self, ctx: ModuleContext) -> None:

        from themi_home.little_cues import BUTTON, Cues
        from themi_home.web import little_pages

        library = ctx.provide(HelpLibrary(ctx.services))
        cues = ctx.provide(Cues(ctx.services, library))  # KL2
        ctx.button(BUTTON, cues.on_button)
        ctx.periodic("little.cues", timedelta(minutes=15), cues.send_due)
        from themi_home.little_routines import PictureRoutines
        from themi_home.web.little_wall_pages import helped_part, pictures_part

        pictures = ctx.provide(PictureRoutines(ctx.services))  # KL3
        ctx.wall(pictures_part(pictures))
        if (routines := ctx.services.maybe(keys.routines)) is not None:
            routines.waits.append(pictures.waits)  # HH19
        from themi_home.little_together import TogetherTiles

        ctx.wall(helped_part(ctx.provide(TogetherTiles(ctx.services))))  # KL4
        from themi_home.little_daycare import SICK_INPUT, Daycare, child_sick_day, daycare_swap
        from themi_home.little_kid_steps import KidSteps

        ctx.provide(KidSteps(ctx.services))  # KL7
        from themi_home.little_stories import CalmStories, calm_story

        ctx.provide(CalmStories(ctx.services))  # KL8
        ctx.tool(calm_story)
        daycare = ctx.provide(Daycare(ctx.services))  # KL6
        ctx.periodic("little.daycare", timedelta(minutes=30), daycare.evening)
        ctx.tool(daycare_swap)
        ctx.tool(child_sick_day)
        ctx.services.energy.declare_input(*SICK_INPUT)
        travel = ctx.services.maybe(keys.travel)
        if travel is not None:  # KL5: her time to get ready, in the leave times
            from themi_home.little_ready import LeaveWithHer

            travel.child_ready.append(LeaveWithHer(ctx.services))
        children = ctx.services.maybe(keys.children)
        if children is not None:
            children.keeps_if(  # KS9
                "children_little", "your picture routines",
                "SELECT 1 FROM little_routines WHERE child_id = ? LIMIT 1",
            )  # fmt: skip
            children.keeps_if(
                "children_little", "your daycare days",
                "SELECT 1 FROM little_daycare_week WHERE child_id = ? LIMIT 1",
            )  # fmt: skip
            children.on_turn_on.append(move_settings_across(ctx.services))
            # On her card on /children while she's in the stage, not on every household's
            # More page: a family without a little one sees nothing new.
            children.links.append(
                lambda child: list(PAGES) if children.in_stage(child.id, STAGE) else []
            )
        ctx.web(little_pages.routes)
