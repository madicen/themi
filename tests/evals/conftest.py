"""Eval plumbing: the chosen backend, and pass rates printed (and saved) at the end."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.evals.conversation import Scored, load
from tests.evals.conversation import summary as conversation_summary
from tests.evals.pacing import PacedFactory
from tests.evals.providers import EvalBackend, backend
from tests.evals.scoring import Outcome, format_summary, load_cases, part_of, summarise

RESULTS_DIR = Path(__file__).with_name("results")
OUTCOMES: list[Outcome] = []
CONVERSATION_RESULTS: list[Scored] = []  # CM1c


@pytest.fixture(scope="session")
def eval_backend(request: pytest.FixtureRequest) -> EvalBackend:
    chosen = backend(str(request.config.getoption("--provider")))
    if isinstance(chosen, str):
        pytest.skip(chosen)
    return chosen


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Each case, `--repeat` times (P5): a second run tells a real change from noise."""
    repeat = max(1, int(metafunc.config.getoption("--repeat") or 1))
    part = str(metafunc.config.getoption("--part") or "")
    if "conversation_case" in metafunc.fixturenames:  # EV1: repeated like the rest
        each = [(case, run) for case in part_of(load(), part) for run in range(1, repeat + 1)]
        names = [c.id if repeat == 1 else f"{c.id}-run{run}" for c, run in each]
        metafunc.parametrize(("conversation_case", "run"), each, ids=names)
        return
    if "case" not in metafunc.fixturenames or "run" not in metafunc.fixturenames:
        return
    cases = load_cases()
    if "multi" not in str(metafunc.config.getoption("-k") or ""):
        # F80h: several model calls each, about 80 requests: only as their own slice
        cases = [c for c in cases if c.category != "multi"]
    cases = part_of(cases, part)
    params = [(case, run) for case in cases for run in range(1, repeat + 1)]
    ids = [case.id if repeat == 1 else f"{case.id}-run{run}" for case, run in params]
    metafunc.parametrize(("case", "run"), params, ids=ids)


@pytest.fixture(scope="session")
def eval_routing(request: pytest.FixtureRequest) -> str:
    return str(request.config.getoption("--routing"))


@pytest.fixture(scope="session")
def eval_factory(eval_backend: EvalBackend) -> PacedFactory:
    """Shared by every case, so the per-minute limits span the whole run."""
    return PacedFactory(eval_backend.rpm)


def pytest_terminal_summary(terminalreporter, exitstatus: int, config: pytest.Config) -> None:
    if CONVERSATION_RESULTS:
        _conversation_summary(terminalreporter, config)
    if not OUTCOMES:
        return
    provider = str(config.getoption("--provider"))
    routing = str(config.getoption("--routing"))
    summary = summarise(OUTCOMES)
    terminalreporter.write_sep("=", "AI behaviour evals")
    terminalreporter.write_line(format_summary(f"{provider}, {routing} tools", summary))
    repeated = summary["runs"] > 1
    for outcome in OUTCOMES:
        if not outcome.passed:
            run = f" (run {outcome.run})" if repeated else ""
            terminalreporter.write_line(f"  {outcome.case.id}{run}: {'; '.join(outcome.problems)}")
    RESULTS_DIR.mkdir(exist_ok=True)
    # The real date: this names a results file, it isn't app logic.
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    path = RESULTS_DIR / f"{provider}-{routing}-{stamp}.json"
    path.write_text(
        json.dumps(
            {
                "provider": provider,
                "routing": routing,
                "summary": summary,
                "cases": [
                    {
                        "id": o.case.id,
                        "category": o.case.category,
                        "case_hash": o.case.digest,
                        "passed": o.passed,
                        "problems": o.problems,
                        "calls": o.calls,
                        "call_steps": o.call_steps,
                        "refused": o.refused,
                        "answers": o.answers,
                        "replies": o.replies,
                        "sent": o.sent,
                        "run": o.run,
                        "model_seconds": o.model_seconds,
                        "tools_sent": o.tools_sent,
                        "tools_chars": o.tools_chars,
                    }
                    for o in OUTCOMES
                ],
            },
            indent=2,
        )
    )
    terminalreporter.write_line(
        f"Saved {path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path}"
    )


def _conversation_summary(terminalreporter, config: pytest.Config) -> None:
    """CM1c: precision and recall per kind of item, and the cases that went wrong."""
    provider = str(config.getoption("--provider"))
    kinds = conversation_summary(CONVERSATION_RESULTS)
    terminalreporter.write_sep("=", "Conversation evals (CM1c, CV8)")
    passed = sum(r.passed for r in CONVERSATION_RESULTS)
    terminalreporter.write_line(f"{provider}: {passed}/{len(CONVERSATION_RESULTS)} cases right")
    for kind, c in kinds.items():
        terminalreporter.write_line(
            f"  {kind}: precision {c['precision']}, recall {c['recall']} "
            f"({c['hits']} right, {c['extras']} made wrongly, {c['misses']} missed)"
        )
    for r in CONVERSATION_RESULTS:
        if not r.passed:
            terminalreporter.write_line(
                f"  {r.case.id}: missed {r.misses or 'nothing'}, made {r.extras or 'nothing'}"
            )
    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")  # names a file; not app logic
    (RESULTS_DIR / f"conversation-{provider}-{stamp}.json").write_text(
        json.dumps(
            {
                "provider": provider,
                "kinds": kinds,
                "cases": [
                    {
                        "id": r.case.id,
                        "passed": r.passed,
                        "hits": r.hits,
                        "misses": r.misses,
                        "extras": r.extras,
                        "calls": r.calls,
                        "replies": r.replies,
                    }
                    for r in CONVERSATION_RESULTS
                ],
            },
            indent=2,
        )
    )
