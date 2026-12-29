"""IN3a: only the mail hub and its services read a message's service id or its labels."""

from __future__ import annotations

from pathlib import Path

from tools.check_mail import problems

REPO_SRC = Path(__file__).resolve().parents[2] / "src"


def plant(src: Path, rel: str, text: str) -> None:
    path = src / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_the_real_code_keeps_to_it() -> None:
    assert problems(REPO_SRC) == []


def test_reading_either_outside_the_hub_fails(tmp_path: Path) -> None:
    plant(tmp_path, "themi_google/triage.py", 'sql = "SELECT e.service_id FROM emails e"\n')
    plant(
        tmp_path,
        "themi_home/spending.py",
        'row = db.one("SELECT * FROM emails WHERE id = 1")\nif row["labels"]:\n    pass\n',
    )
    assert [p.split(": ")[0] for p in problems(tmp_path)] == [
        "themi_google/triage.py:1",
        "themi_home/spending.py:2",
    ]


def test_the_hub_the_services_and_other_things_called_labels_may(tmp_path: Path) -> None:
    sql = 'sql = "SELECT service_id, labels FROM emails"\n'
    plant(tmp_path, "themi/mail/hub.py", sql)
    plant(tmp_path, "themi_google/connectors/gmail/service.py", sql)
    plant(tmp_path, "themi/web/usage.py", 'page["labels"] = ["Gemini"]\n')
    plant(tmp_path, "themi_google/words.py", '"""Never reads service_id."""\n')
    assert problems(tmp_path) == []
