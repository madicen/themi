"""The test runs' memory limit and lock are only for a computer that asks for them."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
PARALLEL_RUNS = ("test", "test-py", "durations", "cov-run")

pytestmark = pytest.mark.skipif(shutil.which("make") is None, reason="needs make")


def commands(home: Path, target: str) -> str:
    """What `make target` would run for someone whose home folder is `home`."""
    # not this run's own make settings: these tests may themselves be run by make
    env = {"HOME": str(home), "PATH": os.environ["PATH"]}
    made = subprocess.run(
        ["make", "-n", target], cwd=ROOT, env=env, capture_output=True, text=True, check=True
    )
    return made.stdout


@pytest.mark.parametrize("target", PARALLEL_RUNS)
def test_a_computer_without_the_file_runs_at_full_power(tmp_path: Path, target: str) -> None:
    ran = commands(tmp_path, target)
    assert "-n auto" in ran
    assert "limited_run" not in ran


@pytest.mark.parametrize("target", PARALLEL_RUNS)
def test_a_computer_with_the_file_is_limited(tmp_path: Path, target: str) -> None:
    settings = tmp_path / ".config/themi/make.mk"
    settings.parent.mkdir(parents=True)
    settings.write_text("TEST_WORKERS ?= 3\nTEST_RUNNER ?= tools/limited_run.sh 6G\n")
    ran = commands(tmp_path, target)
    assert "-n 3" in ran
    assert "tools/limited_run.sh 6G" in ran
