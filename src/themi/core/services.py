"""Everything the agent and its tools reach, in one place.

Later prompts plug in by adding to the lists here: approvals register an
awaiting-item source and a button handler, rules and memory fill in
`rules()` and `facts_for()`, the energy engine replaces `energy`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol

from themi.accounts import AccountStore, Member
from themi.accounts.household import HouseholdSettings
from themi.accounts.preferences import Preferences
from themi.ai.router import AIRouter
from themi.ai.settings import AISettingsStore
from themi.autonomy import Autonomy
from themi.channels.calibration import PdaCalibrator
from themi.channels.channel_set import ChannelSet
from themi.channels.events import InboundEvent
from themi.channels.outbox import Outbox
from themi.channels.surfaces import answering_on
from themi.core.kept_pictures import KeptPictures
from themi.core.prompts import OpenItem
from themi.core.tools import ToolRegistry
from themi.modules.mirrors import Mirrors
from themi.modules.prompt import PromptFragment, compose_system
from themi.modules.registry import Registry
from themi.modules.report import StartReport
from themi.modules.wall import WallPart
from themi.modules.web import (
    AccountsSection,
    MenuEntry,
    Owned,
    OwnedBy,
    Panel,
    SettingsSection,
    Waiting,
    WebPages,
)
from themi.usage import UsageBook

if TYPE_CHECKING:
    from themi.core.colours import ColourSource
    from themi.core.routing import EmbeddingRouter
    from themi.core.rules import Rulebook
    from themi.core.unsafe import Unsafe
    from themi.core.which_task import TaskNamer
    from themi.energy.outcomes import OutcomeTracker

Decision = Literal["yes", "no", "later"]


class EnergyLabeler(Protocol):
    def label(self, member: Member) -> str: ...

    def suggested_level(self, member: Member) -> str | None: ...

    def observe_inbound(self, member: Member) -> None: ...

    def record(self, member: Member, source: str, value: float, note: str = "") -> bool: ...

    def state(
        self,
        member: Member,
        kind: str,
        on: bool,
        *,
        until: datetime | None = None,
        reason: str = "",
    ) -> None:
        """EM2a: a module starts or ends a state (burnout, break, sick, away)."""
        ...

    def declare_input(
        self,
        name: str,
        words: str,
        short: str,
        sources: tuple[str, ...] = (),
        weight: float | None = None,
    ) -> None:
        """EM3: a module's own tracking switch, and the signal sources it governs. CV7:
        `weight`, its sources' starting multiplier when it isn't 1."""
        ...

    def what_works(self, member: Member) -> str:
        """EM8b: what kinds and shapes of message land with them, in words."""
        ...

    def forget(self, member: Member, source: str, note: str) -> None:
        """EM6: take back signals a module recorded (a deleted journal entry's day read)."""
        ...

    def forget_last(self, member: Member, source: str, note: str) -> None:
        """WS1: take back the latest such signal from the last hour (a Done undone)."""
        ...

    def add_condition(self, name: str, condition: Any, input_name: str | None) -> None:
        """EM6: a condition of a person's day, `condition(member, day) -> bool`."""
        ...

    def add_load_source(self, name: str, source: Any, input_name: str) -> None:
        """EM5: a module's load, `source(member, start, end) -> [Load]`, under a switch."""
        ...

    def declare_kind(self, kind: str, row: str) -> None:
        """EM2b: what a module's outbox kind teaches (capacity, capacity_half, receptivity,
        neither)."""
        ...


class NoEnergyReadYet:
    """For tests and tools that run without the energy model."""

    def label(self, member: Member) -> str:
        return "no read yet"

    def suggested_level(self, member: Member) -> str | None:
        return None

    def observe_inbound(self, member: Member) -> None:
        return None

    def record(self, member: Member, source: str, value: float, note: str = "") -> bool:
        return False

    def state(
        self,
        member: Member,
        kind: str,
        on: bool,
        *,
        until: datetime | None = None,
        reason: str = "",
    ) -> None:
        return None

    def declare_input(
        self,
        name: str,
        words: str,
        short: str,
        sources: tuple[str, ...] = (),
        weight: float | None = None,
    ) -> None:
        return None

    def what_works(self, member: Member) -> str:
        return ""

    def forget(self, member: Member, source: str, note: str) -> None:
        return None

    def forget_last(self, member: Member, source: str, note: str) -> None:
        return None

    def add_condition(self, name: str, condition: Any, input_name: str | None) -> None:
        return None

    def add_load_source(self, name: str, source: Any, input_name: str) -> None:
        return None

    def declare_kind(self, kind: str, row: str) -> None:
        return None


# F57a: how many of their own last messages are searched for facts with the latest one.
EARLIER_MESSAGES = 2


def their_last(history: Sequence[Any], count: int = EARLIER_MESSAGES) -> list[str]:
    """The text of the person's own last `count` messages in `history` (logged messages,
    oldest first), not Themi's replies."""
    said = [m.text for m in history if getattr(m, "direction", "") == "in" and m.text]
    return said[-count:] if count else []


@dataclass(frozen=True)
class AwaitingItem:
    """Something waiting on a yes/no from this member (an approval, a rule to lock)."""

    key: str
    summary: str
    resolve: Callable[[Decision], Awaitable[str]]  # returns what to tell the person
    # The Telegram messages that asked this person, once sent. A bare "yes" only answers
    # the item if Themi hasn't asked anything else since.
    message_ids: tuple[int, ...] = ()
    # CH4: it may be shown, and answered, on a screen others can see (the wall).
    shared: bool = False


AwaitingSource = Callable[[Member], list[AwaitingItem]]
OpenItemSource = Callable[[Member], list[OpenItem]]
EventHandler = Callable[[InboundEvent], Awaitable[None]]
CommandHandler = Callable[[Member, str], Awaitable[None]]  # (member, text after the command)
# For commands that need the whole message, such as what it replies to.
EventCommandHandler = Callable[[InboundEvent, str], Awaitable[None]]
# RC3a: a typed message a feature takes before the model sees it ("next" while cooking).
# (event, member, text) -> True when it was taken.
TextHandler = Callable[[InboundEvent, Member, str], Awaitable[bool]]


@dataclass
class Services(Registry):
    store: AccountStore
    ai_settings: AISettingsStore
    router: AIRouter
    outbox: Outbox
    calibrator: PdaCalibrator
    tools: ToolRegistry
    autonomy: Autonomy
    energy: EnergyLabeler = field(default_factory=NoEnergyReadYet)
    awaiting_sources: list[AwaitingSource] = field(default_factory=list)
    open_item_sources: list[OpenItemSource] = field(default_factory=list)
    # VA4: what devices have left and how fast it goes (the feeders' food, the litter box's
    # sani-solution), each a callable returning `themi_home.supplies.Supply`s.
    supply_sources: list[Callable[[], list[Any]]] = field(default_factory=list)
    button_handlers: dict[str, EventHandler] = field(default_factory=dict)
    # F103g: the button kinds whose card asks "which one?": answered by naming a button too,
    # and from the wall's talk sheet (`themi.core.choice_cards`).
    choice_cards: set[str] = field(default_factory=set)
    # CH4: the trust-tier categories whose cards may be answered on a screen others can see
    # (each module's `on_shared_screens`), and the button kinds that never are.
    shared_actions: set[str] = field(default_factory=set)
    own_screen_buttons: set[str] = field(default_factory=set)
    reaction_handlers: list[EventHandler] = field(default_factory=list)
    commands: dict[str, CommandHandler] = field(default_factory=dict)
    event_commands: dict[str, EventCommandHandler] = field(default_factory=dict)
    command_help: dict[str, str] = field(default_factory=dict)
    site_url: str = ""  # the website's base address, for /site links
    tool_routing: str = "groups"  # P5: or "all", every tool on every call; P7b "embeddings"
    conversation_rollout: str = "trial"  # CM1a: "off", "trial" or "on"
    group_router: EmbeddingRouter | None = None  # P7b, used when tool_routing is "embeddings"
    task_namer: TaskNamer | None = None  # P8b: which open task a message names, by meaning
    rulebook: Rulebook | None = None
    outcomes: OutcomeTracker | None = None
    # CR3: what the agent's context reads from modules, set by the module that has it.
    calendar_source: Callable[[Member], str] | None = None  # the calendar module (K1)
    # DC14: the household's colours as chosen (the wall's columns), set by the Wall module;
    # without it `themi.core.colours` gives the defaults.
    colour_source: ColourSource | None = None
    lands_source: Callable[[Member], str] | None = None  # reactions (S5)
    # memory: (member, message, their earlier messages) -> (pinned, notes)
    facts_source: Callable[[Member, str, Sequence[str]], tuple[list[str], list[str]]] | None = None
    # BD1a: tool groups a member's state calls for, whatever the words (a session going on).
    group_sources: list[Callable[[Member], set[str]]] = field(default_factory=list)
    # F60a (bug #260): the same, from what the message names (a routine item still open).
    text_group_sources: list[Callable[[Member, str], set[str]]] = field(default_factory=list)
    # CV5: lines for the agent's context from a member's state (a talk going on).
    turn_lines: list[Callable[[Member], str]] = field(default_factory=list)
    # CV7: more of a person's own record that search_journal finds (their talks).
    journal_extras: list[Callable[[Member, str], list[str]]] = field(default_factory=list)
    # RC1b onwards: what each action on a "recipe" button does (show, cook, grocery card...).
    recipe_buttons: dict[str, EventHandler] = field(default_factory=dict)
    text_handlers: list[TextHandler] = field(default_factory=list)  # RC3a
    # MG5: holds on an account (moved away, its old copy read-only): (member, what) to a
    # reason, or None. `what` is an outbox kind, "chat" for something they said, or
    # "web:<path>" for a change on the website.
    account_holds: list[Callable[[Member, str], str | None]] = field(default_factory=list)
    # AP4: a module's pages that a visit on a shared screen doesn't open (`themi.web.visits`)
    not_in_visits: list[str] = field(default_factory=list)
    # AP8b: whether a request comes from a screen everyone here uses (a paired wall frame)
    shared_screens: list[Callable[[Any], bool]] = field(default_factory=list)
    # AP8b: told of a website sign-in that was signed out (its cookie)
    sign_out_listeners: list[Callable[[str], None]] = field(default_factory=list)
    # AP8b: the people whose phone shows Themi's messages with Private on too, by name
    phones_ring: Callable[[], set[str]] | None = None
    # MG5: answers something a held member said, in place of everything else
    held_replies: list[Callable[[Member, str], Awaitable[None]]] = field(default_factory=list)
    # TP4: who has medicine reminders, by name, for the page that turns Private on
    # TP7: a module's own step on the welcome page (a `themi.web.welcome.Step`, as it is now)
    welcome_steps: list[Callable[[], Any]] = field(default_factory=list)
    medicine_people: list[Callable[[], Iterable[str]]] = field(default_factory=list)
    web_pages: list[WebPages] = field(default_factory=list)  # CR4: modules' pages
    # CR7a: each loaded module's per-member preferences, for the settings page.
    preference_models: list[type[Preferences]] = field(default_factory=list)
    # CR7c: each loaded module's household settings, for the family and accounts pages.
    household_models: list[type[HouseholdSettings]] = field(default_factory=list)
    # CR17a: the dashboard's panels, the Accounts page's sections, and links in "Waiting
    # on you", from modules.
    dashboard_panels: list[Panel] = field(default_factory=list)
    wall_parts: list[WallPart] = field(default_factory=list)  # AR7: modules' cards on the wall
    # CR17b: each loaded pack's `web` folder, by its short name ("home", "google"): its
    # page templates, and its static files under /static/<name>/.
    web_folders: dict[str, Path] = field(default_factory=dict)
    # CR19: the loaded AI provider modules' adapters, by kind (the router builds from
    # these), and the loaded capabilities ("voice_notes", "pictures", "image_generation").
    ai_adapters: dict[str, Callable[[Any], Any]] = field(default_factory=dict)
    capabilities: set[str] = field(default_factory=set)
    # CR20b: the channels people talk to Themi on (channel modules add theirs).
    channels: ChannelSet = field(default_factory=ChannelSet)
    # CR21b: displays and apps keeping lists, tasks or routines in step (the wall).
    mirrors: Mirrors = field(default_factory=Mirrors)
    accounts_sections: list[AccountsSection] = field(default_factory=list)
    # MP4: (module, what it added): its Settings and Accounts sections and menu entries
    owned: list[tuple[str, Owned]] = field(default_factory=list)
    waiting_links: list[Waiting] = field(default_factory=list)
    # CR8a: the system prompt's parts: the template's persona and rewordings, the rules.
    persona: str = ""
    prompt_fragments: list[PromptFragment] = field(default_factory=list)
    prompt_overrides: dict[str, str] = field(default_factory=dict)
    # CR9: the modules each role may use (the template's roles); a role not named, or one
    # with "*", may use them all.
    role_modules: dict[str, set[str] | None] = field(default_factory=dict)
    # F34l: each member's latest picture, in memory only, for a follow-up (and F34o's reports).
    kept_pictures: KeptPictures = field(default_factory=KeptPictures)
    # SP1: what happened to each module at start, for the Modules page and the dashboard
    start_report: StartReport = field(default_factory=StartReport)
    # SP4: what the Modules page reads: the instance's config (a themi.config.InstanceConfig,
    # None when nothing was read) and the environment as read (never shown: it holds secrets)
    instance_config: Any = None
    settings: Any = None  # SP5: the app's themi.settings.Settings, when it was run from them
    # SP6: stop Themi cleanly and start it again (the runtime's); None when nothing runs it
    restart: Callable[[], None] | None = None
    # What modules keep open (an MQTT session, a client), closed when Themi stops: (name, close)
    closers: list[tuple[str, Callable[[], Awaitable[object]]]] = field(default_factory=list)
    environment: dict[str, str] = field(default_factory=dict, repr=False)
    cooking_end_listeners: list[Callable[[Any, str], None]] = field(default_factory=list)

    @cached_property
    def unsafe(self) -> Unsafe:
        """BO3: who answers when someone sounds unsafe. Never off, so it isn't a module."""
        from themi.core.unsafe import Unsafe

        return Unsafe(self)

    @property
    def usage(self) -> UsageBook:
        """UC1: the meters and what each has used (the router keeps it, as it counts)."""
        return self.router.usage

    def add_command(self, name: str, handler: CommandHandler, description: str) -> None:
        self.commands[name] = handler
        self.command_help[name] = description

    def add_event_command(self, name: str, handler: EventCommandHandler, description: str) -> None:
        """A command whose handler gets the whole message (for its Reply target, say)."""
        self.event_commands[name] = handler
        self.command_help[name] = description

    def owned_by(self, name: str) -> OwnedBy:
        """MP4: what module `name` added to the website (nothing, while it's off)."""
        mine = [item for module, item in self.owned if module == name]
        return OwnedBy(
            tuple(i for i in mine if isinstance(i, SettingsSection)),
            tuple(i for i in mine if isinstance(i, AccountsSection)),
            tuple(i for i in mine if isinstance(i, MenuEntry)),
        )

    def command_menu(self) -> list[tuple[str, str]]:
        """For Telegram's command menu: (name without the slash, description)."""
        return [(name.lstrip("/"), words) for name, words in self.command_help.items()]

    def awaiting(self, member: Member) -> list[AwaitingItem]:
        """What waits on them. CH4: while they're answered on a screen others can see, only
        what may be shown there."""
        waiting = [item for source in self.awaiting_sources for item in source(member)]
        return [i for i in waiting if i.shared] if self.on_shared_screen(member) else waiting

    def waiting_elsewhere(self, member: Member) -> list[AwaitingItem]:
        """CH4: what `awaiting` left out: it's for their phone or the website."""
        if not self.on_shared_screen(member):
            return []
        waiting = [item for source in self.awaiting_sources for item in source(member)]
        return [i for i in waiting if not i.shared]

    def on_shared_screen(self, member: Member) -> bool:
        """They're being answered on a screen others in the house can see (the wall)."""
        return self.channels.is_shared(answering_on(member.id))

    def may_show_card(self, kind: str, payload: Mapping[str, Any]) -> bool:
        """CH4: whether a button of this kind may be on a screen others can see."""
        if kind == "approval":
            return self.autonomy.action(int(payload["action"])).category in self.shared_actions
        return kind not in self.own_screen_buttons

    def open_items(self, member: Member) -> list[OpenItem]:
        items = [OpenItem(f"Waiting on you: {a.summary}") for a in self.awaiting(member)]
        for source in self.open_item_sources:
            items.extend(source(member))
        for row in self.outbox.queued(member.id):
            items.append(OpenItem(f"Scheduled to send later: {row['text'][:80]}"))
        return items

    def allowed_modules(self, member: Member) -> set[str] | None:
        """CR9: the modules this person's role may use; None is all of them."""
        return self.role_modules.get(str(member.role))

    def may_use(self, member: Member, tool: str) -> bool:
        allowed = self.allowed_modules(member)
        return allowed is None or self.tools.module_of(tool) in allowed | {"core"}

    def system_text(self) -> str:
        """The system prompt's stable part: the persona, then the core's and the loaded
        modules' rules (CR8a)."""
        persona = self.persona.replace("{surfaces}", self.channels.in_words())  # HH1
        text = compose_system(persona, self.prompt_fragments, self.prompt_overrides)
        return self.tools.in_its_words(text)  # TP6

    def calendar_context(self, member: Member) -> str:
        """Today's and tomorrow's events this person may see, for the model (K1)."""
        return self.calendar_source(member) if self.calendar_source is not None else ""

    def what_lands(self, member: Member) -> str:
        """What works with this person, in words: how they respond to kinds and shapes of
        message (EM8b), then what their reactions say (S5)."""
        parts = [
            self.energy.what_works(member),
            self.lands_source(member) if self.lands_source is not None else "",
        ]
        return "; ".join(p for p in parts if p)

    def rules(self, member: Member) -> tuple[list[str], list[str]]:
        """(locked household rules, the member's own personal rules), for the system prompt."""
        return self.rulebook.prompt_rules(member) if self.rulebook is not None else ([], [])

    def facts_for(
        self, member: Member, message: str = "", earlier: Sequence[str] = ()
    ) -> tuple[list[str], list[str]]:
        """(pinned facts for the system prompt, notes retrieved for this message). `earlier`:
        their own last messages (F57a), whose matches fill any places left."""
        if self.facts_source is None:
            return [], []
        return self.facts_source(member, message, earlier)
