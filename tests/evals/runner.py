"""Running one eval case in a fresh household (shared by the evals and their dry run)."""

from __future__ import annotations

import json
import time as timer
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from tests.evals.household import STEPS, read_family_calendar, set_up
from tests.evals.pacing import PacedFactory
from tests.evals.providers import EvalBackend
from tests.evals.scoring import Case, Outcome, model_replies, score
from tests.evals.state import snapshot, state_parts, state_problems
from tests.fakes.google_oauth import _Refresh
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import Member
from themi.ai.adapters.gemini import DEFAULT_EMBEDDING_MODEL as GEMINI_EMBEDDING_MODEL
from themi.ai.settings import AITask, RouteEntry
from themi.core.tools import ALIASES
from themi.storage.secrets import Secret
from themi_google import keys
from themi_google.connectors.google.oauth import LINK_SCOPES
from themi_home.body_double import MODE_WORDS
from themi_home.groceries import list_summary


def use_backend(scenario: Scenario, chosen: EvalBackend) -> None:
    ai = scenario.app.ai_settings
    for name in ("Erin", "Husband"):
        member = scenario.member(name)
        models = [chosen.model] + ([chosen.fallback_model] if chosen.fallback_model else [])
        chain = []
        for n, model in enumerate(models, start=1):
            added = ai.add_backend(
                member,
                member.id,
                f"Eval {chosen.name} {n}",
                chosen.kind,
                model=model,
                base_url=chosen.base_url,
                api_key=chosen.api_key,
                supports_audio=False,
            )
            chain.append(RouteEntry(added.id))
        for task in AITask:
            if task not in (AITask.TRANSCRIPTION, AITask.EMBEDDING):
                ai.set_chain(member, member.id, task, chain)
        if chosen.kind == "gemini":  # P7b: embeddings need an embedding model
            embedding = RouteEntry(chain[0].backend_id, GEMINI_EMBEDDING_MODEL)
            ai.set_chain(member, member.id, AITask.EMBEDDING, [embedding])


async def apply_setup(scenario: Scenario, case: Case, built: dict[str, Any] | None = None) -> None:
    member = scenario.member(case.speaker)
    services = scenario.app.services
    for step in case.setup:
        if "stage_grocery" in step:
            items = list(step["stage_grocery"])
            await services.autonomy.stage(
                "grocery_list_add",
                member,
                list_summary(items),
                {"items": items},
                "groceries.add",
            )
        elif "task" in step:
            await _task(scenario, member, step)
        elif "list" in step:
            assert services.maybe(keys.lists) is not None
            services.get(keys.lists).create(member, step["list"], personal=False)
        elif "noise" in step:
            await _noise(scenario, member, step["noise"])
        elif "body_double" in step:  # BD1a: a session going on, {"body_double": "sprint"}
            assert services.maybe(keys.body_double) is not None
            mode = MODE_WORDS[step["body_double"]]
            await services.get(keys.body_double).start(member, mode=mode, label="my work")
        elif "home" in step:  # F80h: Erin's calendar linked and the family's home saved
            await _home(scenario, str(step["home"]))
        elif "place" in step:  # F80h: {"place": address, "from_home": minutes}
            _place(scenario, step)
        elif "leg" in step:  # F80h: {"leg": [from, to, minutes]}
            travel = scenario.travel
            assert travel is not None, "a leg needs the fake travel"
            start, end, minutes = step["leg"]
            travel.leg(start, end, int(minutes))
        elif "event" in step:  # F80h: on Erin's calendar, then read
            _event(scenario, step["event"])
            await scenario.run_periodic("calendar.busy")
        elif "fact" in step:  # F80h: something the family told Themi ("places")
            now = clock.now().isoformat()
            scenario.app.db.execute(
                "INSERT INTO facts (scope, member_id, subject, fact, created_at, updated_at) "
                "VALUES ('family', NULL, ?, ?, ?, ?)",
                (step.get("subject", "places"), step["fact"], now, now),
            )
        elif "routine" in step:
            assert scenario.cozyla is not None, "a routine case needs the fake wall"
            uid = f"m-{case.speaker.lower()}"
            for item in step["routine"]:
                scenario.cozyla.add_routine(uid, item["title"], item["part"])
            await scenario.run_periodic("routines.wall")  # EV1: Themi has them too, as it would
        elif any(key in step for key in STEPS):  # EV2
            await set_up(scenario, step, built or {})
        else:
            raise ValueError(f"unknown setup step {step}")


async def _task(scenario: Scenario, member: Member, step: dict[str, Any]) -> None:
    """A task of theirs: {"task": title}, and optionally "due" ("today", "tomorrow" or a
    date), "at" ("HH:MM"), "both" (either of them, F19c and O1) and "for" (someone else's,
    by name: T2)."""
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    if set(step) == {"task"}:  # as the cases before O1 had it: matched, and nudged
        await board.create(member, step["task"], "errand", 1)
        return
    today = scenario.today()
    due = step.get("due")
    day = {"today": today, "tomorrow": today + timedelta(days=1)}.get(due) if due else None
    if due and day is None:
        day = date.fromisoformat(due)
    at = time.fromisoformat(step["at"]) if "at" in step else None
    whose = scenario.member(step["for"]) if "for" in step else member
    task = await board.create(
        member, step["task"], "errand", 1, day, assignee=whose, due_time=at, nudge=False
    )
    if step.get("both"):
        await board.make_either(task.id)


ERIN_ADDRESS = "erin@gmail.com"  # the address the fake Google links for Erin
HOME_SPOT = (37.700, -122.400)


async def _home(scenario: Scenario, address: str) -> None:
    from urllib.parse import urlsplit

    from tests.fixtures.web import sign_in, web_client

    google, travel = scenario.google, scenario.travel
    assert google is not None and travel is not None, "a calendar case needs the fakes"
    travel.place(address, *HOME_SPOT)
    async with web_client(scenario) as site:
        (reply,) = await scenario.say("Erin", "/link gmail")
        callback = urlsplit(google.consent(reply.splitlines()[-1], ERIN_ADDRESS))
        assert (await site.get(f"{callback.path}?{callback.query}")).status_code == 200
        csrf = await sign_in(scenario, site, "Erin")
        await site.post("/family/home", data={"csrf": csrf, "address": address})
    await read_family_calendar(scenario)


def _place(scenario: Scenario, step: dict[str, Any]) -> None:
    """A place on the fake map, a little way from home or at its own "at": [lat, lon], and its
    drive from home."""
    travel = scenario.travel
    assert travel is not None, "a place needs the fake travel"
    n = len(travel.places)
    lat, lon = step.get("at") or (HOME_SPOT[0] + 0.02 * (n + 1), HOME_SPOT[1] - 0.01 * (n + 1))
    travel.place(str(step["place"]), float(lat), float(lon))
    home = scenario.app.db.one("SELECT address FROM family_home WHERE id = 1")
    if "from_home" in step and home is not None:
        travel.leg(str(home["address"]), str(step["place"]), int(step["from_home"]))


def _event(scenario: Scenario, event: dict[str, Any]) -> None:
    """{"title", "start": "HH:MM", "end": "HH:MM", "day": "today"|"tomorrow"|date,
    "location"}: on Erin's own calendar."""
    from zoneinfo import ZoneInfo

    gcal = scenario.gcal
    assert gcal is not None, "an event needs the fake calendar"
    family = scenario.app.store.get_family()
    tz = ZoneInfo(family.timezone if family else "UTC")
    day = {"today": scenario.today(), "tomorrow": scenario.today() + timedelta(days=1)}.get(
        str(event.get("day", "today"))
    ) or date.fromisoformat(str(event["day"]))
    at = lambda hhmm: datetime.combine(day, time.fromisoformat(hhmm), tz).isoformat()  # noqa: E731
    gcal.add_event(
        ERIN_ADDRESS, at(event["start"]), at(event["end"]), summary=event["title"],
        location=event.get("location", ""),
    )  # fmt: skip


async def _noise(scenario: Scenario, member: Member, mails: list[dict[str, str]]) -> None:
    """Their inbox, linked and synced, with these emails offered for archiving as noise, as
    triage leaves them (bug #67). Needs the Scenario built with the fake Gmail."""
    services = scenario.app.services
    google = scenario.google
    assert google is not None and services.maybe(keys.gmail) is not None, (
        "this case needs fake Gmail"
    )
    address = f"{member.name.lower()}@gmail.com"
    token = f"eval-refresh-{member.id}"
    google.state.refresh_tokens[token] = _Refresh(address, LINK_SCOPES)
    account = scenario.app.store.add_linked_account(
        member, member.id, "google", address, Secret(token)
    )
    scenario.app.store.update_linked_account(member, account.id, watched=True)
    gmail = scenario.gmail
    assert gmail is not None
    for mail in mails:
        gmail.deliver(address, sender=mail["sender"], subject=mail["subject"], text=".")
    await scenario.run_periodic("gmail.poll")
    for row in scenario.app.db.query(
        "SELECT * FROM emails WHERE account_id = ? ORDER BY id", (account.id,)
    ):
        await services.autonomy.stage(
            "email_archive_noise",
            member,
            f"Probably noise, to archive: {row['subject']} (from {row['from_name']})",
            {"email_id": row["id"]},
            "gmail.archive",
        )


def _kept_energy(
    scenario: Scenario, member: Member, mark: int, calls: list[tuple[str, dict[str, Any]]]
) -> None:
    """EV1: an energy remark the model left, and Themi's backstop recorded after the turn
    (S1), counts as noted: what matters is that it's kept."""
    if any(name.startswith("log_energy") for name, _ in calls):
        return
    row = scenario.app.db.one(
        "SELECT value FROM energy_signals WHERE id > ? AND member_id = ? AND source = 'text_note'",
        (mark, member.id),
    )
    if row is not None:
        calls.append(("log_energy_note", {"effect": row["value"], "by": "backstop"}))


def missing_tools(scenario: Scenario, case: Case) -> list[str]:
    return [t for t in case.requires if scenario.app.services.tools.get(t) is None]


def tools_size(tools: Sequence[Any]) -> int:
    """The tools' schemas as characters, roughly as they go to the model."""
    return len(
        json.dumps(
            [
                {"name": t.name, "description": t.description, "schema": t.input_schema}
                for t in tools
            ]
        )
    )


def _shown(scenario: Scenario) -> int:
    """How many files, pictures and changed cards the chat has had: an answer too (EV4)."""
    ways = ("sendDocument", "sendPhoto", "editMessageText", "editMessageCaption")
    return sum(len(scenario.telegram.calls(way)) for way in ways)


async def run_case(
    scenario: Scenario,
    case: Case,
    chosen: EvalBackend,
    paced: PacedFactory | None = None,
    run: int = 1,
    built: dict[str, Any] | None = None,
) -> Outcome:
    """Set up, send the message, and score the tool calls and replies. Each model call is
    timed with the real clock (Themi's is frozen), less any wait for the per-minute pace.
    `built`: the case's fakes (`household.fakes`)."""
    use_backend(scenario, chosen)
    await scenario.start()
    calls: list[tuple[str, dict[str, Any]]] = []
    refused: list[bool] = []  # EV7: for each call, whether Themi turned it down
    answers: list[str] = []  # EV7: what each call told the model, cut short, for judging
    steps: list[int] = []
    model_steps = [0]
    seconds: list[float] = []
    sent_tools: list[Sequence[Any]] = []
    registry = scenario.app.services.tools
    original = registry.run
    router = scenario.app.services.router
    original_client = router.client_for

    async def recording(call, ctx):  # type: ignore[no-untyped-def]
        if not (registry.get(call.name) or call.name in ALIASES):  # EV1: a made-up name
            return await original(call, ctx)  # does nothing
        calls.append((call.name, dict(call.arguments)))
        steps.append(model_steps[0])
        result = await original(call, ctx)
        refused.append(bool(result.is_error))
        answers.append(str(result.content)[:400])
        return result

    def counting_client(member_id, task):  # type: ignore[no-untyped-def]
        client = original_client(member_id, task)
        chat = client.chat

        async def counted(*args, **kwargs):  # type: ignore[no-untyped-def]
            model_steps[0] += 1
            tools = args[2] if len(args) > 2 else kwargs.get("tools", ())
            if tools and not sent_tools:
                sent_tools.append(tools)
            began, waited = timer.monotonic(), paced.waited if paced else 0.0
            try:
                return await chat(*args, **kwargs)
            finally:
                pacing = (paced.waited if paced else 0.0) - waited
                seconds.append(round(timer.monotonic() - began - pacing, 2))

        client.chat = counted  # type: ignore[method-assign]
        return client

    registry.run = recording  # type: ignore[method-assign]
    router.client_for = counting_client  # type: ignore[method-assign]
    try:
        await apply_setup(scenario, case, built)
        calls.clear()  # EV2: what the setup ran isn't the model's doing
        refused.clear()
        answers.clear()
        steps.clear()
        member = scenario.member(case.speaker)
        # Not "ids above the last": a message taken back since gives its id to the next (EV3).
        before = {
            (r["id"], r["text"]) for r in scenario.app.db.query("SELECT id, text FROM outbox")
        }
        signals = scenario.app.db.scalar("SELECT COALESCE(MAX(id), 0) FROM energy_signals")
        shown = _shown(scenario)
        for said in case.said:  # F80h: a correction case says several things in turn
            await scenario.say(case.speaker, said)
        sent = [
            (r["kind"], r["text"])
            for r in scenario.app.db.query(
                "SELECT id, kind, text FROM outbox WHERE member_id = ? "
                "AND priority = 'reply' ORDER BY id",
                (member.id,),
            )
            if (r["id"], r["text"]) not in before
        ]
        _kept_energy(scenario, member, signals, calls)
        outcome = score(
            case,
            calls,
            model_replies(sent),
            member.pda_strength,
            answered=bool(sent) or _shown(scenario) > shown,
            refused=refused,
        )
        if case.state and not outcome.unavailable:  # F80h: how the household ended up
            snap = snapshot(scenario)
            found = state_problems(case.state, snap)
            if found:  # the parts first, then what's wrong with each
                outcome.problems[:0] = [state_parts(case.state, snap), *found]
            outcome.tools_ok = outcome.tools_ok and not found
        outcome.sent = sent
        outcome.refused = refused
        outcome.answers = answers
        outcome.call_steps = steps + [model_steps[0]] * (len(calls) - len(steps))
        outcome.run = run
        outcome.model_seconds = seconds
        if sent_tools:
            outcome.tools_sent = len(sent_tools[0])
            outcome.tools_chars = tools_size(sent_tools[0])
        return outcome
    finally:
        await scenario.stop()
