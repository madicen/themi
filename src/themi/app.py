"""Assemble Themi from its parts.

One function builds the whole object graph, so the CLI, the scenario
harness and `themi run` (prompt 10) all run the same wiring.

CR2c: `build_app` builds the core and loads the modules it's given in one call; which
those are is `themi.config`'s to say (AR5a: nothing here knows a pack). The list's order is
the order things install in, which is the order of Telegram's command menu and of each hook
list, so a module goes where its feature was.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from themi.accounts import AccountStore
from themi.accounts import region as home_region
from themi.accounts.connections import Connections
from themi.accounts.moving import AccountMoves
from themi.ai.embeddings import RouterEmbedder, VectorCache
from themi.ai.retry import Sleep
from themi.ai.router import HEDGE_AFTER, AIRouter, ProviderFactory, module_factory
from themi.ai.settings import AISettingsStore
from themi.autonomy import Autonomy, ExecutorRegistry
from themi.backup import BackupConfig, places
from themi.backup.job import BackupJob
from themi.channels.base import Channel
from themi.channels.calibration import PdaCalibrator
from themi.channels.channel_set import ChannelSet
from themi.channels.outbox import Outbox
from themi.channels.pda import AIRewriter, PdaShield
from themi.config import Template, load_template
from themi.core.agent import Agent
from themi.core.approvals import ApprovalsUI
from themi.core.model_gone import ModelGone
from themi.core.people import PeopleTalk
from themi.core.prompts import CORE_RULES
from themi.core.pronouns import set_pronouns, set_themi_pronouns
from themi.core.routing import EmbeddingRouter
from themi.core.rules import Rulebook
from themi.core.services import Services
from themi.core.starter_tools import STARTER_TOOLS
from themi.core.tools import SETTINGS, ToolRegistry
from themi.core.which_task import TaskNamer
from themi.energy import EnergyModel
from themi.energy.bundles import Bundles
from themi.energy.conditions import REST_HINTS, late_night
from themi.energy.outcomes import OutcomeTracker
from themi.energy.relearn import relearn_once
from themi.energy.windows import EnergyReceptivity
from themi.list_apps import ListApps
from themi.modules import Module, ModuleContext, PeriodicTask, StartReport, as_job
from themi.modules.portal import Portal
from themi.outside import Home
from themi.scheduler import Scheduler
from themi.storage.db import Database
from themi.storage.secrets import Cipher
from themi.updates import ServerControl
from themi.voice_inbox import VoiceInbox

ChannelFactory = Callable[[AccountStore], Channel]  # CR20a1: any channel

__all__ = ["App", "ChannelFactory", "PeriodicTask", "build_app"]

log = logging.getLogger(__name__)


@dataclass
class App:
    db: Database
    store: AccountStore
    ai_settings: AISettingsStore
    router: AIRouter
    channel: ChannelSet  # CR20b: every channel, as one
    outbox: Outbox
    services: Services
    agent: Agent
    approvals: ApprovalsUI
    rulebook: Rulebook
    periodic: list[PeriodicTask] = field(default_factory=list)
    # Queued background work (the Runtime adds the periodic tasks to it too).
    scheduler: Scheduler | None = None
    server: ServerControl | None = None  # updates and restarts from the website (D3a)
    modules: list[Module] = field(default_factory=list)  # CR16: what was loaded, in order


def build_app(
    db: Database,
    cipher: Cipher,
    make_channel: ChannelFactory | None,
    *,
    modules: list[Module],
    provider_factory: ProviderFactory | None = None,
    sleep: Sleep = asyncio.sleep,
    backup: BackupConfig | None = None,
    tool_routing: str = "groups",
    conversation_mode: str = "trial",
    control_dir: Path | None = None,
    hedge_after: float | None = HEDGE_AFTER,
    template: Template | None = None,
    report: StartReport | None = None,
) -> App:
    """`modules`: what to load, in order: a real start's `resolve_start`, or `on_clients`
    for one on fakes (`themi.config`).
    `template`: the persona and prompt rewordings (CR8a); the family's when None.
    `report`: what `resolve_start` found (SP1); given, a module whose install raises is
    left out and noted in it, and Themi starts. Without it, every module is noted as on
    and an install that raises stops the build, as before."""
    template = template or load_template("family")
    # ----- the core -------------------------------------------------------------------
    store = AccountStore(db, cipher)
    store.home_words = template.words  # TP6
    ai_settings = AISettingsStore(db, cipher)
    # CR19: backends are built with the loaded AI provider modules' adapters.
    adapters: dict[str, Any] = {}
    router = AIRouter(
        ai_settings,
        factory=provider_factory or module_factory(adapters),
        sleep=sleep,
        hedge_after=hedge_after,
    )
    if report is not None and report.private:  # TP3: only an AI at home answers
        router.home = Home()
    # CR20b: the channels, as one for the core. A factory given here is Telegram's (the
    # runner's and the tests'); channel modules add theirs as they install.
    channel = ChannelSet()
    if make_channel is not None:
        channel.add("telegram", make_channel(store))
    energy = EnergyModel(store)
    outbox = Outbox(store, channel, PdaShield(AIRewriter(router)), EnergyReceptivity(energy))
    channel.family_group = outbox.family_group  # IN20a
    outcomes = OutcomeTracker(store, energy.kinds)  # EM2b: modules declare their kinds
    outcomes.read = energy.read_for  # EM6: stays inside the energy package
    outcomes.residual_listeners.append(energy.modifiers.observe)
    outcomes.facts = energy.receptivity.facts  # EM8a
    energy.declare_input(*REST_HINTS)  # EM6: core's own switch, on by default
    home_region.refresh(store)  # HH12
    family_now = store.get_family()
    energy.add_condition(
        "late_night", late_night(store, family_now.timezone if family_now else "UTC"), "rest_hints"
    )
    outbox.sent_listeners.append(outcomes.on_sent)
    tools = ToolRegistry(list(STARTER_TOOLS))
    tools.add_group(SETTINGS)  # CR8b: the core's own; modules add theirs
    tools.reword(template.tools, template.groups, template.swaps)  # CR12: the template's own words
    services = Services(
        tool_routing=tool_routing,
        conversation_rollout=conversation_mode,
        group_router=EmbeddingRouter(RouterEmbedder(router), VectorCache(db), tools.examples),
        task_namer=TaskNamer(RouterEmbedder(router), VectorCache(db)),
        store=store,
        ai_settings=ai_settings,
        ai_adapters=adapters,
        router=router,
        outbox=outbox,
        calibrator=PdaCalibrator(store),
        tools=tools,
        autonomy=Autonomy(store, ExecutorRegistry()),
        energy=energy,
        outcomes=outcomes,
        persona=template.persona,  # CR8a
        prompt_fragments=list(CORE_RULES),
        prompt_overrides=dict(template.prompt),
        role_modules={  # CR9; MP5: "*" less some, of the modules given
            name: role.allowed(m.name for m in modules) for name, role in template.roles.items()
        },
        channels=channel,
    )
    router.gone_listeners.append(ModelGone(services))  # F61c (bug #267)
    scheduler = Scheduler(db)
    ctx = ModuleContext(services, scheduler=scheduler)
    approvals = ctx.provide(ApprovalsUI(services.autonomy, outbox))
    approvals.install(services)
    rulebook = ctx.provide(Rulebook(services.autonomy, outbox))
    ctx.provide(Connections(store, outbox))  # IN7: the services with accounts to add
    ctx.provide(AccountMoves(store))  # IN14
    rulebook.install(services)
    services.tools.register(set_themi_pronouns)  # F35a
    services.tools.register(set_pronouns)  # F87
    services.unsafe.install()  # BO3
    people = PeopleTalk(services)  # HH3
    people.install()
    ctx.provide(energy)  # core, until the energy model becomes a module
    agent = ctx.provide(Agent(services))  # reads services per message, so it can come first
    channel.handler = agent
    connections = ctx.get(Connections)
    ctx.provide(VoiceInbox(store, agent.take_in, connections.lost))  # IN18
    ctx.provide(ListApps())  # IN19
    ctx.periodic("outbox.flush", timedelta(seconds=30), outbox.flush, prompt=True)
    ctx.periodic("approvals.resurface", timedelta(minutes=5), approvals.resurface)
    ctx.periodic("people.changes", timedelta(minutes=15), people.say_changes)
    ctx.periodic("approvals.expire", timedelta(hours=1), approvals.expire)
    ctx.periodic("rules.expire_drafts", timedelta(hours=1), rulebook.expire_drafts)

    bundles = Bundles(energy, outbox)  # EM8b
    outbox.bundled = bundles.held_until
    outbox.shape_hint = lambda m: (
        "Keep it short."
        if m.tracks("message_timing") and energy.receptivity.keep_short(m.id)
        else ""
    )

    async def energy_upkeep() -> int:
        relearn_once(db, energy.kinds)  # EM2b: the first run after the update re-learns
        expired = outcomes.expire()
        await bundles.offer()  # EM8b: at most one offer a day per person
        return expired

    ctx.periodic("energy.expire_outcomes", timedelta(minutes=15), energy_upkeep)
    services.button_handlers["bundle"] = bundles.on_button
    ctx.periodic("usage.prune", timedelta(hours=6), as_job(services.usage.prune))  # UC1

    # ----- the modules ----------------------------------------------------------------
    loaded = ctx.load(*modules, tolerant=report is not None)
    if report is None:
        report = StartReport(template=template.name)
        for module in loaded:
            report.note(module.name, "on", type(module).kind)
    for name, reason in ctx.failed.items():  # SP1: left out as they installed
        state = "off" if reason.startswith("it needs") else "failed"
        kind = next((type(m).kind for m in modules if m.name == name), "feature")
        report.note(name, state, kind, reason)
    services.start_report = report
    for status in report.modules.values():  # F83g: once, here, not each time a job would run
        if status.state == "needs_library":
            log.warning("%s isn't in this install: %s", status.name, status.reason)

    for surface in channel.channels.values():  # CH2: a page's messages count once they're seen
        if (told := getattr(surface, "seen_listeners", None)) is not None:
            told.append(outcomes.seen)

    # ----- the core again: updates from the website, and backups -----------------------
    server = ServerControl(services, control_dir, private=router.home is not None)
    server.install()
    portal = Portal(services, cipher)  # SP5: what the Modules page does
    portal.install()
    services.provide(Portal, portal)
    ctx.periodic("modules.announce", timedelta(minutes=1), portal.announce)  # SP6
    if control_dir is not None:
        ctx.periodic("server.results", timedelta(minutes=1), server.check)
    if backup is not None:
        for place in places(backup, cipher):  # TP10: storage, a folder, or both
            job = BackupJob(store, place, outbox, home=router.home)
            name = "backup.folder" if place.place == "folder" else "backup.nightly"
            ctx.periodic(name, timedelta(hours=1), job.run)
    return App(
        db,
        store,
        ai_settings,
        router,
        channel,
        outbox,
        services,
        agent,
        approvals,
        rulebook,
        ctx.jobs,
        scheduler,
        server,
        modules=loaded,
    )
