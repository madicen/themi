"""A release stops before it tags anything when it couldn't sign the Android app."""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "tools" / "check_app_key.sh"
needs_keytool = pytest.mark.skipif(shutil.which("keytool") is None, reason="needs Java's keytool")


def check(key: str, password: str) -> tuple[int, str]:
    env = {**os.environ, "THEMI_APP_KEY": key, "THEMI_APP_KEY_PASSWORD": password}
    done = subprocess.run([SCRIPT], env=env, capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout + done.stderr


@pytest.fixture
def keystore(tmp_path: Path) -> str:
    return made(tmp_path / "a.jks", "themi")


def made(path: Path, alias: str) -> str:
    subprocess.run(
        ["keytool", "-genkeypair", "-keystore", path, "-alias", alias, "-keyalg", "RSA",
         "-dname", "CN=Try", "-storepass", "trytrytry", "-keypass", "trytrytry"],
        check=True, capture_output=True, timeout=60,
    )  # fmt: skip
    return base64.b64encode(path.read_bytes()).decode()


@pytest.mark.parametrize(
    ("key", "password", "says"),
    [
        ("", "x", "THEMI_APP_KEY is missing or empty"),  # v0.15.3 was released like this
        ("eA==", "", "THEMI_APP_KEY_PASSWORD is missing or empty"),
    ],
)
def test_a_missing_or_empty_secret_stops_the_release(key: str, password: str, says: str) -> None:
    code, said = check(key, password)
    assert code == 1 and "::error::" in said and says in said


@needs_keytool
def test_a_good_key_passes_and_nothing_secret_is_printed(keystore: str) -> None:
    code, said = check(keystore, "trytrytry")
    assert code == 0, said
    assert "trytrytry" not in said and keystore[:40] not in said


@needs_keytool
def test_a_key_that_cannot_sign_stops_the_release(keystore: str, tmp_path: Path) -> None:
    for key, password, says in (
        (keystore, "wrong-one", "doesn't open the keystore"),
        ("not base64!", "trytrytry", "isn't a keystore in base64"),
        (made(tmp_path / "b.jks", "other"), "trytrytry", "no key called themi"),
    ):
        code, said = check(key, password)
        assert code == 1 and says in said
        assert "trytrytry" not in said and "wrong-one" not in said
