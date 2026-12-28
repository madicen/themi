"""KS1 (Children: School Age Plan): the School age stage, from five to nine. She chooses a few
of the family's real jobs and owns them for a season.

Once a season, with a parent, she picks one to three family chores to own until a date
(`child_jobs`); picking none is a fine answer, and the next choosing is offered when the
season ends. A chosen job comes off the list of the person who had it (the task board sets
it aside) and goes to her until the date; she can swap or drop one at any time. When the
season ends her jobs go back to whoever had them, and a parent is offered the next choosing:
nothing carries on unasked.

The age note on each chore comes from the help library (KL1, with lines from five on), and a
parent can let her pick one before the age it gives. An allowance, if the family gives one,
stays outside Themi at this stage. There are no points, totals or streaks anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time, timedelta
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator

from themi import clock
from themi.accounts import Child, InvalidValue, Member, NotFound, PermissionDenied
from themi.accounts.household import HouseholdSettings
from themi.accounts.together import sentence
from themi.channels.kinds import COMPANY, MessageKind
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.core.tools import ToolGroup
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, ModuleContext, Said, icons
from themi.standard.tasks import Task, TaskBoard
from themi_home import keys
from themi_home.children import Children, Stage, StageModule
from themi_home.little import HelpLibrary, LittleSettings, age_words

STAGE = "school"
STAGES = (STAGE, "tween")  # KT1: everything here carries on through the Tween stage
MAX_JOBS = 3
SEASON_KIND = "child.jobs_season"  # a parent is offered the next choosing
PAGES = (("Her jobs", "/children/jobs"), ("Activities", "/children/activities"))
SCHOOL = ToolGroup(
    name="school_age",
    description="what's on a school-age or tween child's day: events, jobs and reminders",
    words=(
        "(?:her|his|their|the kids?'?s?)'?s? day|what'?s (?:she|he|they) got|"
        "what does (?:she|he|they) have|(?:her|his|their) (?:jobs today|reminders)"
    ),
    examples=(
        "What's on Wren's day?",
        "What has Theo got today?",
        "What does he have today?",
        "Anything on Wren's plate today?",
        "What are Theo's jobs today?",
        "Does Wren have soccer today?",
        "Is there anything on their day after school?",
        "What reminders has Wren set for today?",
        "What's Theo doing this afternoon?",
        "Has she got practice today?",
        "What's on the kids' day today?",
        "Tell me what Wren has on today",
    ),
    tools=("child_today",),
    order=118,
)

# Set aside from everyone's lists while it's hers (the board's `set_aside`)
HERS = "SELECT task_id FROM child_jobs WHERE ended_at IS NULL"


class SchoolSettings(HouseholdSettings):
    """KS1: what carries over from Little, and the seasons."""

    module: ClassVar[str] = "children_school"
    row_order: ClassVar[int] = 60
    contacts: tuple[str, ...] = Field(
        default=(),
        title="Who to call",
        description="A line each: 'Robin (555) 010-2231', 'Pediatrician after hours ...'.",
    )
    allergies: str = Field(default="", title="Allergies", description="As her doctor told you.")
    her_events: tuple[str, ...] = Field(
        default=(),
        title="Her events",
        description="Words in an event's title that mean she's going ('soccer', 'piano'). An "
        "event that names her counts anyway.",
    )
    season_ends: tuple[str, ...] = Field(
        default=("03-15", "06-15", "09-15", "12-15"),
        title="When a season of jobs ends",
        description="Month and day, a line each ('06-15'): her jobs last until the next one, "
        "and then the next choosing is offered.",
    )

    school_senders: tuple[str, ...] = Field(
        default=(),
        title="School email senders",
        description="An address or a domain a line each ('office@lincoln.k12.ca.us', "
        "'lincoln.k12.ca.us'): their mail becomes events and her bag list. Grades and reports "
        "are never put on the wall.",
    )
    recipe_night: str = Field(
        default="",
        title="Her recipe night",
        description="A day of the week ('Friday'): the dish one of you cooks that evening is "
        "cooked with her, and kept as her recipe. Empty for none.",
    )
    school_out: str = Field(
        default="15:00",
        title="School's out",
        description="When 'after school' is, for her reminders (24-hour, like 15:00).",
    )

    @property
    def school_out_time(self) -> time:
        return time.fromisoformat(self.school_out)

    @field_validator("school_out")
    @classmethod
    def _out(cls, value: str) -> str:
        try:
            return time.fromisoformat(value.strip()).strftime("%H:%M")
        except ValueError as exc:
            raise ValueError(f"{value!r} isn't a time like 15:00") from exc

    @field_validator("recipe_night")
    @classmethod
    def _night(cls, value: str) -> str:
        day = value.strip().capitalize()
        days = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
        if day and day not in days:
            raise ValueError(f"{value!r} isn't a day of the week")
        return day

    @field_validator("season_ends")
    @classmethod
    def _days(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        days = tuple(v.strip() for v in value if v.strip())
        for day in days:
            try:
                date.fromisoformat(f"2028-{day}")
            except ValueError as exc:
                raise ValueError(f"{day!r} isn't a month and day like 06-15") from exc
        return days


@dataclass(frozen=True)
class Job:
    id: int
    child_id: int
    task_id: int
    title: str
    from_day: date
    until_day: date


@dataclass(frozen=True)
class Choice:
    """A family chore on the choosing screen: who does it now and its age note."""

    task: Task
    owner: str  # "Michael now", "Either of you", or "" when nobody has it
    note: str  # the help library's line, "Not yet · from age 9", or ""
    allowed: bool  # at her age, or a parent let her


def word_set(text: str) -> set[str]:
    return set("".join(c if c.isalnum() else " " for c in text.casefold()).split())


def season_end(today: date, ends: tuple[str, ...]) -> date:
    """The next season's end after today (a week at least, so a choosing never ends at
    once)."""
    soonest = today + timedelta(days=7)
    found = []
    for year in (today.year, today.year + 1):
        for day in ends:
            at = date.fromisoformat(f"{year}-{day}")
            if at >= soonest:
                found.append(at)
    return min(found) if found else today + timedelta(days=90)


class SchoolJobs:
    """KS1: her chosen jobs (`keys.school_jobs`)."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db
        self.talk: Any = None  # KS3: her side of the wall mic (`HerTalk`), once installed
        self.reminders: Any = None  # KS5: her own reminders (`HerReminders`)
        self.email: Any = None  # KS6: the school's mail and her bag list (`SchoolEmail`)
        self.activities: Any = None  # KS7: her activities (`Activities`)
        self.recipe_night: Any = None  # KS8: her recipe night (`RecipeNight`)
        self.privacy: Any = None  # KT1: her privacy scopes (`TweenPrivacy`), from nine
        self.lists: Any = None  # KT2: her own lists (`HerLists`), from nine
        self.trips: Any = None  # KT5: on her own (`Trips`), from nine
        self.projects: Any = None  # KT6: her projects in steps (`HerProjects`), from nine
        self.dinner: Any = None  # KT7: her dinner night (`DinnerNight`), from nine
        self.money: Any = None  # KT8: her savings jar (`SavingsJar`), with an allowance

    @property
    def children(self) -> Children:
        return self.services.get(keys.children)

    def board(self) -> TaskBoard:
        return self.services.get(keys.taskboard)

    def library(self) -> HelpLibrary | None:
        return self.services.maybe(keys.help_library)

    def zone(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def today(self) -> date:
        return clock.now().astimezone(self.zone()).date()

    def school_age(self) -> list[Child]:
        return [c for stage in STAGES for c in self.children.in_stage_now(stage)]

    def in_stages(self, child_id: int) -> bool:
        return any(self.children.in_stage(child_id, stage) for stage in STAGES)

    def scope_for(self, child_id: int, kind: str) -> str:
        """KT1: the privacy scope a new thing she makes gets ('family' before the Tween
        stage, or without its module)."""
        return self.privacy.scope_for(child_id, kind) if self.privacy is not None else "family"

    def _require(self, actor: Member, child_id: int) -> Child:
        if not self.children.can_act_for(actor.id, child_id):
            raise PermissionDenied("Only a parent chooses jobs with a child.")
        if not self.in_stages(child_id):
            raise InvalidValue("Jobs are for the School age and Tween stages.")
        return self.children.get(child_id)

    # ----- the chores she could pick --------------------------------------------------

    def family_chores(self) -> list[Task]:
        """The family's real chores: repeating ones on an adult's list, not medicines and not
        Themi's own, and not one another child owns now."""
        board = self.board()
        owned = {r["task_id"] for r in self.db.query(HERS)}
        seen: dict[int, Task] = {}
        for member in self.store.list_members():
            for task in board.open_for(member):
                if task.repeats and not task.medicine and not task.off_displays:
                    seen.setdefault(task.id, task)
        return [t for i, t in sorted(seen.items()) if i not in owned]

    def _owner(self, task: Task) -> str:
        if task.shared or task.either:
            return sentence(board.together(task).any_of_you) if (board := self.board()) else ""
        if task.assignee is None:
            return ""
        try:
            return f"{self.store.get_member(task.assignee).name} now"
        except NotFound:  # someone no longer here
            return ""

    def note(self, child: Child, task: Task) -> tuple[str, bool]:
        """The age note and whether it's hers to pick at her age."""
        library = self.library()
        if library is None:
            return "", True
        months = child.age_months(self.today())
        fitting = library.for_chore(task.title, months)
        if fitting:
            return child.spoken(fitting[0].line, either=True), True
        later = [e for e in library.entries() if e.matches(task.title) and e.from_months > months]
        if later:
            first = min(e.from_months for e in later)
            return f"Not yet · from age {age_words(first)}", False
        return "", True

    def _overridden(self, child_id: int, task_id: int) -> bool:
        return bool(
            self.db.one(
                "SELECT 1 FROM child_job_overrides WHERE child_id = ? AND task_id = ?",
                (child_id, task_id),
            )
        )

    def choices(self, child: Child) -> list[Choice]:
        mine = {j.task_id for j in self.jobs(child.id)}
        found = []
        for task in [*self.family_chores(), *(self.board().get(t) for t in sorted(mine))]:
            note, allowed = self.note(child, task)
            if not allowed and self._overridden(child.id, task.id):
                note, allowed = f"{note} · a parent said yes", True
            owner = "Hers" if task.id in mine else self._owner(task)
            found.append(Choice(task, owner, note, allowed))
        return found

    def allow(self, actor: Member, child_id: int, task_id: int) -> None:
        """A parent lets her pick one before the help library's age."""
        self._require(actor, child_id)
        self.db.execute(
            "INSERT OR REPLACE INTO child_job_overrides (child_id, task_id, allowed_by, "
            "allowed_at) VALUES (?, ?, ?, ?)",
            (child_id, task_id, actor.id, clock.now().isoformat()),
        )

    # ----- her jobs -------------------------------------------------------------------

    def jobs(self, child_id: int) -> list[Job]:
        rows = self.db.query(
            "SELECT j.*, t.title FROM child_jobs j JOIN tasks t ON t.id = j.task_id "
            "WHERE j.child_id = ? AND j.ended_at IS NULL ORDER BY j.id",
            (child_id,),
        )
        return [
            Job(r["id"], r["child_id"], r["task_id"], r["title"],
                date.fromisoformat(r["from_day"]), date.fromisoformat(r["until_day"]))
            for r in rows
        ]  # fmt: skip

    def job_of(self, task_id: int) -> Job | None:
        """The live job a chore is, if a child owns it now."""
        for child in self.school_age():
            for job in self.jobs(child.id):
                if job.task_id == task_id:
                    return job
        return None

    def until(self) -> date:
        return season_end(self.today(), self.store.household(SchoolSettings).season_ends)

    def current_choosing(self, child_id: int) -> date | None:
        """The day this season's choosing runs until, if there's been one."""
        row = self.db.one(
            "SELECT until_day FROM child_job_choosings WHERE child_id = ? AND until_day > ? "
            "ORDER BY id DESC",
            (child_id, self.today().isoformat()),
        )
        return date.fromisoformat(row["until_day"]) if row else None

    def _pickable(self, child: Child, task_ids: list[int]) -> None:
        if len(task_ids) > MAX_JOBS:
            raise InvalidValue(f"Up to {MAX_JOBS} jobs: pick the ones wanted most.")
        if len(set(task_ids)) != len(task_ids):
            raise InvalidValue("That job's picked already.")
        allowed = {c.task.id for c in self.choices(child) if c.allowed}
        for task_id in task_ids:
            if task_id not in allowed:
                raise InvalidValue("That one isn't a family chore to pick now.")

    def choose(
        self, actor: Member, child_id: int, task_ids: list[int], until: date | None = None
    ) -> list[Job]:
        """This season's choosing, with a parent: none to three jobs until the date. A choosing
        again replaces the jobs she had."""
        child = self._require(actor, child_id)
        until = until or self.current_choosing(child_id) or self.until()
        if until <= self.today():
            raise InvalidValue("The season ends on a day still to come.")
        self._pickable(child, task_ids)
        now, today = clock.now().isoformat(), self.today().isoformat()
        with self.db.transaction():
            self.db.execute(
                "UPDATE child_jobs SET ended_at = ?, ended_how = 'dropped' WHERE child_id = ? "
                "AND ended_at IS NULL",
                (now, child_id),
            )
            for task_id in task_ids:
                self._start(child_id, task_id, today, until, actor.id, now)
            self.db.execute(
                "INSERT INTO child_job_choosings (child_id, until_day, chosen_by, chosen_at) "
                "VALUES (?, ?, ?, ?)",
                (child_id, until.isoformat(), actor.id, now),
            )
        return self.jobs(child_id)

    def _start(
        self, child_id: int, task_id: int, today: str, until: date, by: int, now: str
    ) -> None:
        self.db.execute(
            "INSERT INTO child_jobs (child_id, task_id, from_day, until_day, agreed_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (child_id, task_id, today, until.isoformat(), by, now),
        )

    def _job(self, actor: Member, job_id: int) -> tuple[Child, Job]:
        row = self.db.one(
            "SELECT child_id FROM child_jobs WHERE id = ? AND ended_at IS NULL", (job_id,)
        )
        if row is None:
            raise InvalidValue("That job has ended already.")
        child = self._require(actor, row["child_id"])
        job = next(j for j in self.jobs(child.id) if j.id == job_id)
        return child, job

    def swap(self, actor: Member, job_id: int, task_id: int) -> Job:
        """A swap, any time: this job for another family chore, until the same day."""
        child, job = self._job(actor, job_id)
        others = [j.task_id for j in self.jobs(child.id) if j.id != job_id]
        self._pickable(child, [*others, task_id])
        now = clock.now().isoformat()
        with self.db.transaction():
            self.db.execute(
                "UPDATE child_jobs SET ended_at = ?, ended_how = 'swapped' WHERE id = ?",
                (now, job_id),
            )
            self._start(child.id, task_id, self.today().isoformat(), job.until_day, actor.id, now)
        return next(j for j in self.jobs(child.id) if j.task_id == task_id)

    def drop(self, actor: Member, job_id: int) -> None:
        """She gives one back: it goes back to whoever had it."""
        self._job(actor, job_id)
        self.db.execute(
            "UPDATE child_jobs SET ended_at = ?, ended_how = 'dropped' WHERE id = ?",
            (clock.now().isoformat(), job_id),
        )

    # ----- KS2: her column on the wall ---------------------------------------------------

    def wall_children(self) -> list[Child]:
        """The School age children with the `wall_column` grant: each has a column."""
        return [c for c in self.school_age() if self.children.has_grant(c.id, "wall_column")]

    def may_tick(self, child_id: int) -> bool:
        return self.in_stages(child_id) and self.children.has_grant(child_id, "tick")

    def is_hers(self, child: Child, title: str, place: str = "") -> bool:
        """An event she's going to: it names her, or holds the words of one of her events."""
        said = word_set(f"{title} {place}")
        if {child.name.casefold(), child.called.casefold()} & said:
            return True
        theirs = self.store.household(SchoolSettings).her_events
        return any(word_set(e) and word_set(e) <= word_set(title) for e in theirs)

    def done_since(self, task_id: int, since: str) -> bool:
        """A job's round ticked since the day began (by anyone)."""
        return bool(
            self.db.one(
                "SELECT 1 FROM task_runs WHERE task_id = ? AND done_at >= ? "
                "AND IFNULL(missed, 0) = 0",
                (task_id, since),
            )
        )

    # ----- the season ends ------------------------------------------------------------

    async def seasons(self) -> None:
        """The job: a season over, her jobs go back to whoever had them, and a parent is
        offered the next choosing, once."""
        today = self.today().isoformat()
        now = clock.now().isoformat()
        if self.talk is not None:  # KS3: yesterday's picks go back
            self.talk.tidy()
        if self.email is not None:  # KS6: last week's bag lists
            self.email.tidy()
        self.db.execute(
            "UPDATE child_jobs SET ended_at = ?, ended_how = 'season' WHERE ended_at IS NULL "
            "AND until_day <= ?",
            (now, today),
        )
        for child in self.school_age():
            if self.current_choosing(child.id) is not None:
                continue
            last = self.db.one(
                "SELECT * FROM child_job_choosings WHERE child_id = ? ORDER BY id DESC",
                (child.id,),
            )
            if last is None or last["offered_at"] is not None:
                continue  # never chosen (the page offers the first), or offered already
            await self._offer(child, last["chosen_by"])
            self.db.execute(
                "UPDATE child_job_choosings SET offered_at = ? WHERE id = ?", (now, last["id"])
            )

    async def _offer(self, child: Child, chosen_by: int | None) -> None:
        guardians = self.children.guardians(child.id)
        parent = next((g for g in guardians if g.id == chosen_by), None) or (
            guardians[0] if guardians else None
        )
        if parent is None:
            return
        await self.services.outbox.send(
            parent,
            f"{child.called}'s jobs for the season are done, and they're back with whoever "
            "had them. "
            + child.spoken("Choose the next ones with her when you're both at the wall: ")
            + f"{self.services.site_url.rstrip('/')}/children/jobs",
            priority=Priority.LOW,
            kind=SEASON_KIND,
            dedupe_key=f"school-season:{child.id}:{self.today().isoformat()}",
        )


def move_settings_across(services: Services) -> Any:
    """KS1: turning School age on carries over what Little's settings hold that still applies
    (who to call, allergies, her events), where School age's are still empty."""

    def moved(actor: Member, child_id: int, stage: Stage, before: Stage | None) -> None:
        if stage.id != STAGE or before is None or before.id != "little":
            return
        store = services.store
        little = store.household(LittleSettings)
        school = store.household(SchoolSettings)
        for name in ("contacts", "allergies", "her_events"):
            have, had = getattr(school, name), getattr(little, name)
            if had and not have:
                value = list(had) if isinstance(had, tuple) else had
                store.set_household_value(SchoolSettings.module, name, value)

    return moved


class SchoolModule(StageModule):
    """KS1: five to nine: a few real jobs she chose."""

    name = "children_school"
    actions = ("school_event",)
    own_screen_only = ("school_event",)  # CH4
    stage = STAGE
    title = "School age"
    icon = icons.BACKPACK
    summary = "From five to nine: a few of the family's real jobs she chooses, to own for a season."
    outside = STAYS_HOME
    sample = (
        Said("what needs doing?", me=True),
        Said("Two things are ready now: cat food and the plants. Any of them, or none."),
        Said("the cat food", me=True),
        Said("Cat food is in your column for today."),
    )
    aliases = ("school age", "school", "kid jobs", "her jobs", "chores for kids")
    requires = ("children", "children_little")  # the help library
    # KS6: installed after them, to hear school mail; KS7: and travel, for her activities
    optional = ("email_triage", "calendar", "travel", "cookbook_save")  # KS8: the cookbook
    migrations = Path(__file__).parent / "children_school_schema"
    ownership = own.tables(
        {
            "child_jobs": own.member("child_id"),  # the plan: her jobs' history moves
            "child_job_choosings": own.member("child_id"),
            "child_job_overrides": own.member("child_id"),
            "child_day_picks": own.member("child_id"),  # KS3
            "child_job_slips": own.member("child_id"),  # KS4
            "child_reminders": own.member("child_id"),  # KS5
            "school_emails": own.member("member_id"),  # KS6: the reader's
            "child_bag_items": own.member("child_id"),  # KS6
            "child_activities": own.member("child_id"),  # KS7
            "child_recipes": own.HOUSEHOLD,  # KS8: the family's cookbook, marked as hers
        }
    )
    household = SchoolSettings
    # KS1: the next choosing, offered; KS4: a job a day late, to a parent
    # KS5: hers, asked for; to her own chat from KT
    # KS6: tomorrow's bag list, to her parents
    # KS7: her gear list, to whoever drives her
    message_kinds = (
        MessageKind(SEASON_KIND, "neither", held_by=(*COMPANY, "burnout", "trip")),
        MessageKind("child.job_slip", "neither", held_by=(*COMPANY, "burnout", "trip")),
        MessageKind("child.own_reminder", "neither"),
        MessageKind("child.school_bag", "neither"),
        MessageKind("child.activity_gear", "neither"),
    )
    child_safe_kinds = ("child.own_reminder",)  # KM4: may reach her, once she has a channel
    tool_groups = (SCHOOL,)  # KT1: "what's on Allie's day?"

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.school_talk import PICKED, HerTalk
        from themi_home.school_wall import wall_part
        from themi_home.web import school_pages

        jobs = ctx.provide(SchoolJobs(ctx.services))
        ctx.wall(wall_part(jobs))  # KS2
        jobs.talk = HerTalk(jobs)  # KS3
        from themi_home.school_reminders import HerReminders

        jobs.reminders = HerReminders(jobs)  # KS5
        jobs.talk.intents.insert(0, jobs.reminders.intent)
        from themi_home.school_privacy import KnowsAboutMe
        from themi_home.school_today import child_today

        ctx.tool(child_today)  # KT1

        jobs.talk.intents.append(KnowsAboutMe(jobs).intent)  # KS9
        board = ctx.services.maybe(keys.taskboard)
        if board is not None:  # hers until the date (or the day): off whoever had it
            board.set_aside.append(HERS)
            board.set_aside.append(PICKED)
        ctx.periodic("school.seasons", timedelta(hours=1), jobs.seasons)
        from themi_home.school_slips import BUTTON, Slips

        slips = Slips(jobs)  # KS4
        ctx.button(BUTTON, slips.on_button)
        ctx.periodic("school.slips", timedelta(minutes=30), slips.send_due)
        from themi_home.school_email import SchoolEmail

        jobs.email = SchoolEmail(jobs)  # KS6
        triage = ctx.services.maybe(keys.triage)
        if triage is not None:
            triage.verdict_listeners.append(jobs.email.on_verdict)
        ctx.periodic("school.bag", timedelta(minutes=30), jobs.email.evening)
        from themi_home.school_activities import Activities

        jobs.activities = Activities(jobs)  # KS7
        travel = ctx.services.maybe(keys.travel)
        if travel is not None:
            travel.drives.append(jobs.activities.drives)
            travel.stops.append(jobs.activities.stop)
            travel.with_child.append(jobs.activities.with_child)
        ctx.periodic("school.gear", timedelta(minutes=15), jobs.activities.gear_due)
        from themi_home.school_recipes import RecipeNight

        jobs.recipe_night = RecipeNight(jobs)  # KS8
        ctx.services.cooking_end_listeners.append(jobs.recipe_night.on_end)
        saver = ctx.services.maybe(keys.cookbook_save)
        if saver is not None:
            saver.marks.append(jobs.recipe_night.mark)
        children = ctx.services.maybe(keys.children)
        if children is not None:  # KS9: what this module keeps about her, by kind
            for words, table in (
                ("your jobs", "child_jobs"),
                ("the reminders you ask for", "child_reminders"),
                ("what you bring to school", "child_bag_items"),
                ("your recipes", "child_recipes"),
            ):
                children.keeps_if(
                    self.name, words, f"SELECT 1 FROM {table} WHERE child_id = ? LIMIT 1"
                )
            children.keeps(
                self.name,
                lambda child: [f"when you have {a.name}" for a in jobs.activities.of(child.id)],
            )
            children.on_turn_on.append(move_settings_across(ctx.services))
            children.links.append(lambda child: list(PAGES) if jobs.in_stages(child.id) else [])
        ctx.web(school_pages.routes)
        ctx.web(school_pages.activity_routes)
