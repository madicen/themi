"""EV8: each eval case's record across saved runs."""

import json
from datetime import UTC, datetime
from pathlib import Path

from tests.evals.history import failing, main, records, results_path
from tests.evals.scoring import case_digest


def save(folder: Path, stamp: str, *cases: dict) -> None:
    body = {"provider": "gemini", "routing": "groups", "cases": list(cases)}
    (folder / f"gemini-groups-{stamp}.json").write_text(json.dumps(body))


def run(case_id: str, passed: bool, digest: str = "", **more) -> dict:
    item = {"id": case_id, "passed": passed, "problems": [] if passed else ["expected x"]}
    return {**item, **({"case_hash": digest} if digest else {}), **more}


def test_runs_are_counted_oldest_first(tmp_path: Path) -> None:
    save(tmp_path, "20261218-0900", run("a", False), run("b", True))
    save(tmp_path, "20261217-0900", run("a", True))
    (tmp_path / "conversation-gemini-20261218-0900.json").write_text('{"cases": [{"id": "a"}]}')
    found = records(tmp_path, digests={})
    assert found["a"].marks() == "PF" and found["a"].passes == 1
    assert found["b"].marks() == "P"


def test_a_changed_case_starts_afresh(tmp_path: Path) -> None:
    save(tmp_path, "20261217-0900", run("a", False, "old"), run("a", False, "old"))
    save(tmp_path, "20261218-0900", run("a", True, "new"), run("a", False))  # no hash: counts
    found = records(tmp_path, digests={"a": "new"})
    assert found["a"].marks() == "PF" and found["a"].older == 2


def test_failing_is_under_eighty_percent_of_the_last_ten_worst_first(tmp_path: Path) -> None:
    save(tmp_path, "20261210-0900", *[run("a", False) for _ in range(5)])  # past the last ten
    save(tmp_path, "20261218-0900", *[run("a", True) for _ in range(8)], *[run("a", False)] * 2)
    save(tmp_path, "20261218-1000", run("b", True), run("b", False), run("c", False))
    found = records(tmp_path, digests={})
    assert found["a"].rate() == 0.8
    assert [r.case_id for r in failing(found)] == ["c", "b"]


def test_since_leaves_out_earlier_files(tmp_path: Path) -> None:
    save(tmp_path, "20261217-0900", run("a", False))
    save(tmp_path, "20261218-0900", run("a", True))
    assert records(tmp_path, digests={}, since="20261218")["a"].marks() == "P"


def test_one_case_shows_its_calls_refusals_and_answers(tmp_path: Path) -> None:
    calls = [["add_reminder", {"text": "vet"}], ["create_task", {"title": "vet"}]]
    save(
        tmp_path,
        "20261218-0900",
        run("vet", True, calls=calls, refused=[True, False], answers=["Not set", "Task 1"]),
    )
    shown = main(["--case", "vet"], results=tmp_path)
    assert "add_reminder (refused)" in shown and "-> Not set" in shown
    assert main(["--case", "nope"], results=tmp_path) == "No saved runs of nope."


def test_a_cases_note_doesnt_change_its_hash() -> None:
    item = {"id": "a", "message": "hi", "expect": ["x"]}
    assert case_digest(item) == case_digest({**item, "_note": "why"})
    assert case_digest(item) != case_digest({**item, "expect": ["y"]})


def test_two_runs_in_one_minute_keep_their_own_files(tmp_path: Path) -> None:
    """EV12: part 3 of EV11's run was lost to a run that ended in the same minute."""
    now = datetime(2026, 12, 19, 17, 17, tzinfo=UTC)
    first = results_path(tmp_path, "gemini-groups", now)
    assert first.name == "gemini-groups-20261219-1717.json"
    save(tmp_path, "20261219-1717", run("a", True))
    second = results_path(tmp_path, "gemini-groups", now)
    assert second != first
    second.write_text(first.read_text().replace('"passed": true', '"passed": false'))
    save(tmp_path, "20261219-1718", run("a", True))
    assert records(tmp_path, digests={})["a"].marks() == "PFP"
    assert records(tmp_path, digests={}, since="20261219")["a"].marks() == "PFP"
