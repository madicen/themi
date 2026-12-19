"""EV8: each case's record across the saved runs in `results/`.

    python -m tests.evals.history              every case: runs, passes, its last results
    python -m tests.evals.history --failing    cases under 80% over their last ten runs
    python -m tests.evals.history --case ID    each run of one case: calls, refusals, replies
    --since 20261218                           only runs saved that day or after

A run of an older version of a case (its checks changed since: `case_hash`) is counted apart,
so a case that was fixed starts afresh. Runs saved before EV8 have no hash: they count as the
current version, as nothing says otherwise.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from string import ascii_lowercase
from typing import Any

from tests.evals.scoring import load_cases

RESULTS_DIR = Path(__file__).with_name("results")

RECENT = 10  # --failing looks at this many of a case's latest runs
THRESHOLD = 0.8


@dataclass
class Record:
    case_id: str
    runs: list[dict[str, Any]] = field(default_factory=list)  # oldest first, with "file"
    older: int = 0  # runs of an earlier version of the case, not counted

    @property
    def passes(self) -> int:
        return sum(bool(r["passed"]) for r in self.runs)

    def recent(self, n: int = RECENT) -> list[dict[str, Any]]:
        return self.runs[-n:]

    def rate(self, n: int = RECENT) -> float:
        runs = self.recent(n)
        return sum(bool(r["passed"]) for r in runs) / len(runs) if runs else 1.0

    def marks(self, n: int = RECENT) -> str:
        return "".join("P" if r["passed"] else "F" for r in self.recent(n))

    def problems(self, n: int = 3) -> list[tuple[str, int]]:
        return Counter(p for r in self.runs for p in r.get("problems", [])).most_common(n)


def results_path(folder: Path, name: str, now: datetime) -> Path:
    """Where a run is saved: `<name>-<stamp>.json`, or with a letter after the stamp when a
    run that ended in the same minute has it (EV12)."""
    stamp = f"{now:%Y%m%d-%H%M}"
    taken = (folder / f"{name}-{stamp}{more}.json" for more in ("", *ascii_lowercase))
    return next(path for path in taken if not path.exists())


def records(
    results: Path = RESULTS_DIR, digests: dict[str, str] | None = None, since: str = ""
) -> dict[str, Record]:
    """Each case's runs across the behaviour results (`<provider>-<routing>-<stamp>.json`),
    oldest file first. `digests`: each case's current hash (from cases.json by default)."""
    if digests is None:
        digests = {c.id: c.digest for c in load_cases()}
    found: dict[str, Record] = {}
    for path in sorted(results.glob("*-*-[0-9]*.json"), key=lambda p: p.name.rsplit("-", 2)[-2:]):
        if since and path.name.rsplit("-", 2)[-2] < since:
            continue
        try:
            saved = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(saved, dict) or "routing" not in saved:
            continue  # the conversation and sidecar evals keep their own files
        for item in saved.get("cases", []):
            if not isinstance(item, dict) or "id" not in item or "passed" not in item:
                continue
            record = found.setdefault(item["id"], Record(item["id"]))
            now, then = digests.get(item["id"]), item.get("case_hash")
            if now and then and now != then:
                record.older += 1
                continue
            record.runs.append({**item, "file": path.name})
    return found


def failing(found: dict[str, Record], threshold: float = THRESHOLD) -> list[Record]:
    """Cases under the threshold over their last runs, worst first."""
    low = [r for r in found.values() if r.runs and r.rate() < threshold]
    return sorted(low, key=lambda r: (r.rate(), -len(r.recent()), r.case_id))


def line(record: Record) -> str:
    older = f", {record.older} of an older version" if record.older else ""
    top = "; ".join(f"{p} (x{n})" for p, n in record.problems())
    return (
        f"{record.case_id}: {record.passes}/{len(record.runs)} passed{older}, last "
        f"{record.marks()}" + (f"\n    {top}" if top and record.passes < len(record.runs) else "")
    )


def detail(record: Record) -> str:
    out = [line(record)]
    for run in record.runs:
        out.append(
            f"-- {run['file']} run {run.get('run', 1)}: {'pass' if run['passed'] else 'FAIL'}"
        )
        for problem in run.get("problems", []):
            out.append(f"   ! {problem}")
        refused, answers = run.get("refused", []), run.get("answers", [])
        for i, (name, args) in enumerate(run.get("calls", [])):
            mark = " (refused)" if i < len(refused) and refused[i] else ""
            out.append(f"   {name}{mark} {json.dumps(args)[:160]}")
            if i < len(answers):
                out.append(f"     -> {answers[i][:200]}")
        for reply in run.get("replies", []):
            out.append(f"   > {reply[:300]}")
    return "\n".join(out)


def main(argv: list[str] | None = None, results: Path = RESULTS_DIR) -> str:
    parser = argparse.ArgumentParser(prog="python -m tests.evals.history")
    parser.add_argument("--failing", action="store_true", help="cases under 80%% lately")
    parser.add_argument("--case", help="every run of one case")
    parser.add_argument("--since", default="", help="YYYYMMDD: only runs saved from then")
    args = parser.parse_args(argv)
    found = records(results, since=args.since)
    if args.case:
        record = found.get(args.case)
        return detail(record) if record else f"No saved runs of {args.case}."
    chosen = failing(found) if args.failing else sorted(found.values(), key=lambda r: r.case_id)
    if not chosen:
        return "No case under 80% over its last runs." if args.failing else "No saved runs."
    head = (
        f"{len(chosen)} cases under {THRESHOLD:.0%} over their last {RECENT} runs:"
        if args.failing
        else f"{len(chosen)} cases:"
    )
    return "\n".join([head, *(line(r) for r in chosen)])


if __name__ == "__main__":
    print(main(sys.argv[1:]))
