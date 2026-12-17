"""The scheduled evals run with the key the evals read, and a run with no results isn't green.

From 1 November to 13 December 2026 every weekly run skipped all its cases (the job passed
GEMINI_API_KEY, the evals read GEMINI_TEST_API_KEY) and still showed as passed.
"""

from __future__ import annotations

from pathlib import Path

WORKFLOW = Path(__file__).parents[2] / ".github" / "workflows" / "nightly.yml"


def _evals_job() -> str:
    return WORKFLOW.read_text().split("\n  evals:\n", 1)[1]


def test_the_evals_get_the_test_key_never_the_familys() -> None:
    job = _evals_job()
    assert "GEMINI_TEST_API_KEY: ${{ secrets.GEMINI_TEST_API_KEY }}" in job
    assert " GEMINI_API_KEY:" not in job


def test_a_run_that_saved_no_results_fails() -> None:
    job = _evals_job()
    check = job.split("- name: Something ran", 1)[1].split("- name:", 1)[0]
    assert "tests/evals/results" in check and "exit 1" in check
    assert "continue-on-error" not in check


def test_each_morning_runs_a_seventh_of_the_cases() -> None:
    """EV6: about 290 cases take some 700 requests; the free tier allows 500 a day a model."""
    job = _evals_job()
    assert "--part $(date +%u)/7" in job  # %u: Monday is 1, Sunday 7
    assert "github.event.schedule == '47 10 * * *'" in job
    assert 'cron: "47 10 * * *"' in WORKFLOW.read_text()
