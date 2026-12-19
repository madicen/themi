"""CM1c, CV8: conversation mode against real models. Opt-in, like the other evals:

    make evals EVAL_ARGS='-k conversation'

Each case in conversation_cases.json runs in a fresh household with conversation mode on:
open tasks if the case has them, then the speaker's message to the agent with tools (CV1;
the sidecar CM1c ran is gone). The tool calls that went through are scored; precision and
recall per kind are printed at the end and saved under results/.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from tests.evals.conftest import CONVERSATION_RESULTS
from tests.evals.conversation import SidecarCase, score
from tests.evals.pacing import PacedFactory
from tests.evals.providers import EvalBackend
from tests.evals.runner import use_backend
from tests.evals.scoring import unanswered
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.scenarios.harness import Scenario
from tests.scenarios.test_triage import ERIN, link
from themi.core import keys
from themi.core.agent import LOOKUP

GIVE_UP_AFTER = 3
UNANSWERED: list[str] = []  # in a row, so a used-up quota isn't asked again and again

REFUSED = ("Not ", "There's no", "That task isn't", "No ")


def went_through(scenario: Scenario) -> list[tuple[str, dict]]:
    """The turn's tool calls whose result isn't a refusal, from `reply_tools` (P2a)."""
    rows = scenario.app.db.query("SELECT name, arguments, result FROM reply_tools ORDER BY id")
    return [
        (r["name"], json.loads(r["arguments"] or "{}"))
        for r in rows
        if not str(r["result"] or "").startswith(REFUSED)
        and not LOOKUP.match(r["name"])  # a look-up keeps nothing: not scored
    ]


async def test_conversation_case(
    conversation_case: SidecarCase,
    run: int,  # --repeat
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    eval_backend: EvalBackend,
    eval_factory: PacedFactory,
    request: pytest.FixtureRequest,
) -> None:
    if len(UNANSWERED) >= GIVE_UP_AFTER:
        pytest.skip(f"the last {GIVE_UP_AFTER} cases got no AI answer (quota used up?)")
    case = conversation_case
    google = request.getfixturevalue("fake_google") if case.requires_calendar else None
    gcal = request.getfixturevalue("fake_gcal") if case.requires_calendar else None
    scenario = Scenario(
        family, fake_telegram, google, gcal=gcal, real_models=True, provider_factory=eval_factory
    )
    use_backend(scenario, eval_backend)
    await scenario.start()
    try:
        if case.requires_calendar:
            from tests.fixtures.web import web_client

            async with web_client(scenario) as site:
                await link(scenario, site, google, "Erin", ERIN)  # type: ignore[arg-type]
        member = scenario.member(case.speaker)
        board = scenario.app.services.maybe(keys.taskboard)
        assert board is not None
        ids = {}
        for title in case.tasks:
            ids[title] = (await board.create(member, title, "call", 1, assignee=member)).id
        await scenario.say(case.speaker, "/chat on")
        replies = await scenario.say(case.speaker, case.message)
        scored = score(case, went_through(scenario), ids)
        scored.calls, scored.replies = went_through(scenario), replies
    finally:
        await scenario.stop()
        if eval_backend.pace:
            await asyncio.sleep(eval_backend.pace)  # opt-in evals only: free-tier rate limits
    if unanswered(replies):
        UNANSWERED.append(case.id)
        pytest.skip("no AI backend answered (quota, outage or rate limit)")
    UNANSWERED.clear()
    CONVERSATION_RESULTS.append(scored)
    problems = [f"missed {m}" for m in scored.misses] + [f"made {e}" for e in scored.extras]
    assert scored.passed, "; ".join(problems)
