"""TP1: every module says what it contacts outside the home, and no code that opens an
outside connection goes unsaid."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from themi.config import available_modules
from themi.modules import STAYS_HOME, Outside
from themi.outside import CORE

SRC = Path(__file__).resolve().parents[2] / "src"
# What opens a connection: these libraries, and the services' own.
LIBRARIES = {
    "httpx", "aiohttp", "requests", "websockets", "socket", "urllib.request", "http.client",
    "smtplib", "imaplib", "telegram", "slack_sdk", "openai", "anthropic", "google.genai",
    "google", "gkeepapi", "gpsoauth", "ourgroceries", "roborock", "gehomesdk", "paho",
    "boto3", "tinytuya", "curl_cffi", "imapclient",
}  # fmt: skip
# Each file or folder that opens one, and the modules it's for. A new one is added with the
# module whose `outside` says so (or in `themi.outside.CORE`).
FOR = {
    "themi/ai/adapters/anthropic.py": ("claude",),
    "themi/ai/adapters/cloudflare.py": ("cloudflare",),
    "themi/ai/adapters/gemini.py": ("gemini",),
    "themi/ai/adapters/openai_compat.py": ("openai_compatible",),
    "themi/calendars/caldav.py": ("caldav",),
    "themi/calendars/links.py": ("calendar_links",),
    "themi/channels/slack": ("slack",),
    "themi/channels/discord": ("discord",),
    "themi/channels/telegram.py": ("telegram",),
    "themi/connectors/carriers/": ("parcels",),
    "themi/connectors/flights/": ("flights",),
    "themi/connectors/rates.py": ("expected_emails",),
    "themi/connectors/search.py": ("web_search",),
    "themi/connectors/todoist.py": ("todoist",),
    "themi/connectors/travel.py": ("travel",),
    "themi/connectors/weather.py": ("weather",),
    "themi/mail/imap.py": ("imap_mail",),
    "themi/standard/web_chat_push.py": ("web_chat",),
    "themi_cozyla/connector/": ("cozyla_chores", "cozyla_todos"),
    "themi_google/connectors/gcal/": ("google_calendar",),
    "themi_google/connectors/gdocs.py": ("recipes",),
    "themi_google/connectors/gmail/": ("gmail",),
    "themi_google/connectors/google/": ("google",),
    "themi_google/connectors/gpeople/": ("google_contacts",),
    "themi_google/connectors/gsheets.py": ("expense_sync",),
    "themi_google/connectors/gtasks/": ("google_tasks",),
    "themi_google/parcel": ("parcels",),
    "themi_microsoft/sign_in.py": ("microsoft",),
    "themi_microsoft/graph.py": ("microsoft",),
    "themi_home/connectors/catgenie/": ("catgenie",),
    "themi_home/story_voice.py": ("stories",),  # SY4: the voice, once
    "themi_home/connectors/gkeep/": ("keep",),
    "themi_home/connectors/homeassistant/": ("home_assistant",),
    "themi_home/connectors/homeconnect/": ("home_connect",),
    "themi_home/connectors/ourgroceries/": ("ourgroceries",),
    "themi_home/connectors/recipe_page.py": ("web_recipes",),
    "themi_home/connectors/roborock/": ("roborock",),
    "themi_home/connectors/smarthq/": ("smarthq",),
    "themi_home/connectors/spotify.py": ("spotify",),
    "themi_home/connectors/thinq/": ("thinq",),
    "themi_home/connectors/tuya/": ("tuya",),
    "themi_home/two_homes_wire.py": ("two_homes",),
}
SHARED = {
    "themi/public.py",  # how a link someone gives is opened (IN10a), for whoever says so
    "themi/outside.py",  # Private's guard, which looks up a name to say whether it's at home
    "themi/http.py",  # the TLS settings every client is given
    "themi/runtime.py",  # the website's own port, which others connect to
}


def opens_a_connection(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names = [node.module]
        found |= {n for n in names for lib in LIBRARIES if n == lib or n.startswith(f"{lib}.")}
    return found


def files() -> dict[str, set[str]]:
    return {
        p.relative_to(SRC).as_posix(): libraries
        for p in sorted(SRC.rglob("*.py"))
        if (libraries := opens_a_connection(p))
    }


def test_every_module_says_what_it_contacts() -> None:
    silent = [n for n, cls in available_modules().items() if cls.outside is None]
    assert silent == [], "each needs `outside`: STAYS_HOME, or Outside(who, when)"


def test_code_that_goes_outside_belongs_to_something_that_says_so() -> None:
    core = {f for part in CORE for f in part.files}
    unsaid = [
        f"{f} uses {', '.join(sorted(libraries))}"
        for f, libraries in files().items()
        if f not in SHARED and f not in core and not any(f.startswith(p) for p in FOR)
    ]
    assert unsaid == [], "say it in the module's `outside`, then add the file to FOR"
    known = available_modules()
    for path, names in FOR.items():
        for name in names:
            outside = known[name].outside
            assert outside is not None and outside.when != "never", f"{path}: {name}"


def test_the_lists_name_only_code_thats_there() -> None:
    found = files()
    for path in (*FOR, *SHARED, *(f for part in CORE for f in part.files)):
        assert any(f.startswith(path) for f in found), path


def test_a_module_that_goes_outside_is_found_by_its_code(tmp_path: Path) -> None:
    sneaky = tmp_path / "sneaky.py"
    sneaky.write_text("def go():\n    from google.genai import types\n")
    assert opens_a_connection(sneaky) == {"google.genai"}


@pytest.mark.parametrize(
    ("outside", "words"),
    [
        (STAYS_HOME, "Nothing outside your home, itself"),
        (Outside("the websites recipes are on"), "The websites recipes are on"),
        (Outside("Google", "part", "a cookbook"), "Google, for a cookbook"),
    ],
)
def test_the_words(outside: Outside, words: str) -> None:
    assert outside.words == words


def test_features_that_go_outside_say_so() -> None:
    """A module's kind doesn't tell: these are features, and their use is outside."""
    known = available_modules()
    for name in ("safeway", "web_recipes", "flights", "two_homes", "parcels"):
        outside = known[name].outside
        assert known[name].kind == "feature" and outside and outside.when == "always", name
