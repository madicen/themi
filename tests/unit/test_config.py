"""CR5a: themi.toml, the family template, and modules built from settings."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from themi.app import family_modules
from themi.config import (
    available_modules,
    config_path,
    load_config,
    load_template,
    parse_config,
    resolve_modules,
)
from themi.settings import Settings, SettingsError
from themi.storage.secrets import generate_key
from themi_cozyla.settings import CozylaSettings  # CR21c

KEY = generate_key()
GOOGLE = {"GOOGLE_CLIENT_ID": "id", "GOOGLE_CLIENT_SECRET": "secret"}
COZYLA = {"COZYLA_EMAIL": "a@b.c", "COZYLA_PASSWORD": "pw"}


def settings(**env: str) -> Settings:
    return Settings.from_mapping({"THEMI_SECRET_KEY": KEY, **env})


def before_cr5a(s: Settings) -> list[str]:
    """The module list `build_runtime` gave before CR5a: its options, as it built them
    (CR5b: from the modules' settings, which hold what `Settings` held then)."""
    from themi.connectors.search import choose as choose_search
    from themi.connectors.travel import TravelClient
    from themi.core import connector_settings as cs
    from themi.modules.settings import read_settings
    from themi_cozyla.connector import CozylaClient
    from themi_google import google_settings as gs
    from themi_home import home_settings as hs
    from themi_home.connectors.catgenie import CatGenieConfig
    from themi_home.connectors.gkeep import GKeepAccount
    from themi_home.connectors.gkeep import installed as keep_installed
    from themi_home.connectors.homeconnect import HomeConnectClient
    from themi_home.connectors.ourgroceries import OurGroceriesClient
    from themi_home.connectors.roborock import library as roborock_library
    from themi_home.connectors.spotify import SpotifyClient
    from themi_home.connectors.thinq import mqtt as thinq_mqtt
    from themi_home.connectors.tuya import TuyaConfig

    def read(model: Any) -> Any:
        return read_settings(model, s.environment, {}, "x")

    search = read(cs.SearchSettings)
    options: dict[str, Any] = {
        "google": read(gs.GoogleSettings).config(),
        "grocery_list": OurGroceriesClient(g)
        if (g := read(hs.OurGroceriesSettings).config())
        else None,
        "cozyla": CozylaClient(w) if (w := read(CozylaSettings).config()) else None,
        "travel": TravelClient(read(gs.TravelSettings).tomtom_api_key),
        "search": choose_search(search.backend, search.tavily_api_key, search.firecrawl_api_key),
        "home_connect": HomeConnectClient(h)
        if (h := read(hs.HomeConnectSettings).config())
        else None,
        "spotify": SpotifyClient(sp) if (sp := read(hs.SpotifySettings).config()) else None,
        "thinq": dataclasses.replace(read(hs.ThinqSettings).config(), mqtt=thinq_mqtt.available()),
        "roborock": roborock_library.available(),
        "tuya": TuyaConfig(),
        "catgenie": CatGenieConfig(),
        "keep": GKeepAccount if keep_installed() else None,  # F83g
    }
    return [m.name for m in family_modules(**options)]


def names(config_text: str = "", **env: str) -> list[str]:
    import tomllib

    config = parse_config(tomllib.loads(config_text))
    return [m.name for m in resolve_modules(config, settings(**env))]


@pytest.mark.parametrize(
    "env",
    [
        {},
        GOOGLE,
        {**GOOGLE, **COZYLA, "COZYLA_TODO_LIST": "Family", "COZYLA_CHORES": "1"},
        {**COZYLA, "COZYLA_CHORES": "yes"},
        {"OURGROCERIES_USERNAME": "u", "OURGROCERIES_PASSWORD": "p", "SPOTIFY_CLIENT_ID": "s"},
        {"HOME_CONNECT_CLIENT_ID": "h", "HOME_CONNECT_CLIENT_SECRET": "s", "TAVILY_API_KEY": "t"},
    ],
    ids=["nothing", "google", "google-and-wall", "wall-chores", "groceries-music", "dishwasher"],
)
def test_no_file_gives_the_module_list_build_runtime_gave(env: dict[str, str]) -> None:
    s = settings(**env)
    assert [m.name for m in resolve_modules(load_config(None), s)] == before_cr5a(s)


def test_the_family_template_is_family_modules_in_order() -> None:
    every = SimpleNamespace(
        tasks_url="x", people_url="x", config=SimpleNamespace(todo_list="F", chores=True)
    )
    full = family_modules(
        **{
            k: every
            for k in (
                "google",
                "grocery_list",
                "cozyla",
                "travel",
                "home_connect",
                "spotify",
                "thinq",
                "roborock",
                "tuya",
                "catgenie",
                "smarthq",  # OV2
                "keep",
            )
        }  # type: ignore[arg-type]
    )
    assert load_template("family").modules == tuple(m.name for m in full)


def test_every_installed_module_is_found_by_its_name() -> None:
    known = available_modules()
    assert set(load_template("family").modules) <= set(known)
    assert all(cls.name == name for name, cls in known.items())


def test_a_module_can_be_left_out() -> None:
    assert "safeway" not in names('modules = ["-safeway"]')
    assert "safeway" in names()


def test_leaving_out_what_another_needs_says_which() -> None:
    with pytest.raises(SettingsError, match=r"reminders needs tasks, which themi\.toml removes"):
        names('modules = ["-tasks"]')


def test_an_unknown_module_stops_startup() -> None:
    with pytest.raises(SettingsError, match="there's no module called bogus") as caught:
        names('modules = ["+bogus"]')
    assert str(caught.value).count("bogus") == 1


def test_a_module_named_but_not_set_up_stops_startup() -> None:
    with pytest.raises(SettingsError, match=r"spotify is added in themi\.toml, but its settings"):
        names('modules = ["+spotify"]')
    assert "spotify" in names('modules = ["+spotify"]', SPOTIFY_CLIENT_ID="s")


def test_a_template_connector_not_set_up_is_left_out_with_what_needs_it() -> None:
    found = names()
    assert not {"google", "gmail", "calendar", "email_audit", "google_tasks"} & set(found)
    assert {"google", "gmail", "calendar", "email_audit", "google_tasks"} <= set(names(**GOOGLE))


def test_an_unknown_template_stops_startup() -> None:
    with pytest.raises(SettingsError, match="no template called school"):
        names('template = "school"')


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ('modules = ["safeway"]', 'modules lists "\\+name" or "-name"'),
        ('colour = "blue"', "colour isn't something themi.toml sets"),
        ("[module]\ngmail = 3", r"\[module.gmail\] is a section of settings"),
    ],
)
def test_a_malformed_file_says_what_is_wrong(text: str, problem: str) -> None:
    import tomllib

    with pytest.raises(SettingsError, match=problem):
        parse_config(tomllib.loads(text))


def test_sections_and_workspace_are_kept(tmp_path: Path) -> None:
    path = tmp_path / "themi.toml"
    path.write_text('[workspace]\nname = "Work"\n\n[module.gmail]\npoll_minutes = 2\n')
    config = load_config(path)
    assert config.workspace == {"name": "Work"}
    assert config.sections == {"gmail": {"poll_minutes": 2}}
    assert config.path == path


def test_the_config_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert config_path({}) is None
    (tmp_path / "themi.toml").write_text("")
    assert config_path({}) == Path("themi.toml")
    named = tmp_path / "other.toml"
    named.write_text("")
    assert config_path({"THEMI_CONFIG": str(named)}) == named
    with pytest.raises(SettingsError, match="THEMI_CONFIG names"):
        config_path({"THEMI_CONFIG": str(tmp_path / "missing.toml")})


def test_config_show(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from themi.cli import config_report

    path = tmp_path / "themi.toml"
    path.write_text('modules = ["-safeway"]\n[module.web_search]\nbackend = "tavily"\n')
    report = config_report(settings(TAVILY_API_KEY="secret-key"), {"THEMI_CONFIG": str(path)})
    assert f"Config: {path}" in report and "Template: family" in report
    assert "  tasks\n" in report and "  safeway" in report.split("Left out")[1]
    assert "[module.web_search]\n  backend = 'tavily'" in report
    assert "secret-key" not in report and "tavily_api_key" not in report


def test_a_section_must_be_a_module_with_settings() -> None:
    with pytest.raises(SettingsError, match=r"\[module.gmail\]: gmail has no settings"):
        names("[module.gmail]\npoll_minutes = 2")
    with pytest.raises(SettingsError, match=r"\[module.nope\]: there's no module called nope"):
        names("[module.nope]\nx = 1")
