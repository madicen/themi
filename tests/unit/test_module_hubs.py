"""IN3b: a hub is on whenever one of its services is, and what needs it takes any of them."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.unit.test_config import KEY
from themi.config import InstanceConfig, available_modules, on_clients, resolve_start
from themi.modules import Module, icons
from themi.modules.hubs import hubs, needs_of, switchable, with_hubs, with_split
from themi.modules.planning import Planner
from themi.settings import Settings


def make(module: str, needs: tuple[str, ...] = (), hub: str = "") -> type[Module]:
    class Made(Module):
        name = module
        title = module.title()
        requires = needs
        provides = hub

    return Made


KNOWN = {
    cls.name: cls
    for cls in (
        make("google"),
        make("post"),
        make("gmail", ("google", "post"), "post"),
        make("fastmail", ("post",), "post"),
        make("triage", ("post",)),
        make("digest", ("post", "triage")),
    )
}


def planner(*on: str) -> Planner:
    return Planner(InstanceConfig("t"), KNOWN, lambda _name: on)


def test_a_hub_is_never_listed_and_comes_before_its_first_service() -> None:
    assert hubs(KNOWN) == {"post"} and "post" not in switchable(KNOWN)
    assert with_hubs(["triage", "google", "gmail", "fastmail"], KNOWN) == [
        "triage", "google", "post", "gmail", "fastmail",
    ]  # fmt: skip
    assert with_hubs(["google"], KNOWN) == ["google"]


def test_what_a_person_turns_on_for_a_hub_is_a_service() -> None:
    assert needs_of("triage", KNOWN) == ["gmail"]  # the first there is
    assert needs_of("triage", KNOWN, {"fastmail"}) == ["fastmail"]  # unless one's on
    assert needs_of("gmail", KNOWN) == ["google"]  # its own hub comes with it


def test_turning_something_on_brings_a_service_only_when_none_is_on() -> None:
    assert planner().turn_on("digest").on == ("google", "gmail", "triage", "digest")
    assert planner("fastmail").turn_on("digest").on == ("triage", "digest")


@pytest.mark.parametrize(
    ("going", "off"),
    [
        (["gmail"], ("gmail",)),  # Fastmail is still there
        (["google"], ("google", "gmail")),
        (["fastmail"], ("fastmail",)),
        (["gmail", "fastmail"], ("gmail", "triage", "digest", "fastmail")),
        (["google", "fastmail"], ("google", "gmail", "triage", "digest", "fastmail")),
    ],
)
def test_a_features_mail_can_come_from_the_service_that_stays(
    going: list[str], off: tuple[str, ...]
) -> None:
    both = planner("google", "gmail", "fastmail", "triage", "digest")
    assert set(both.turn_off_many(going).off) == set(off)


def test_the_last_service_takes_the_features_with_it() -> None:
    one = planner("google", "gmail", "triage", "digest")
    assert set(one.turn_off("gmail").off) == {"gmail", "triage", "digest"}


# ----- the real one: mail ------------------------------------------------------------------


def test_an_old_list_of_modules_gains_mail_and_never_saves_it() -> None:
    known = available_modules()
    config = InstanceConfig("empty", added=("google", "gmail", "email_triage"))
    plan = Planner(config, known, lambda _name: ())
    assert plan.as_config().added == ("google", "gmail", "email_triage")
    assert plan.turn_off("gmail").off == ("gmail", "email_triage")
    names = [m.name for m in on_clients({})]
    assert "mail" not in names and "email_triage" not in names  # no service, no hub


def test_a_themi_with_no_google_has_no_mail() -> None:
    settings = Settings.from_mapping({"THEMI_SECRET_KEY": KEY})
    modules, report = resolve_start(InstanceConfig("family"), settings)
    assert not {"mail", "gmail", "email_triage"} & {m.name for m in modules}
    assert report.state("mail") == "off"
    assert (
        report.modules["email_triage"].reason
        == "it needs gmail, imap_mail or outlook_mail, which isn't on"
    )


def test_every_hub_there_is_has_no_page_of_its_own() -> None:
    known = available_modules()
    assert (
        hubs(known) == {"mail", "calendars", "contact_books"} and known["mail"].icon == icons.MAIL
    )
    assert all(hub in known for hub in hubs(known))
    assert SimpleNamespace(names=set(switchable(known))).names == set(known) - hubs(known)


# ----- IN9c: a service that only reads, and a module split in two --------------------------

READER = {
    m.name: m
    for m in (
        make("google"),
        make("tasks"),
        make("cal"),
        make("links", ("cal",), "cal"),
        make("dav", ("cal",), "cal"),
        make("gcal", ("google", "cal"), "cal"),
        make("events", ("cal", "tasks")),
    )
}
READER["links"].reads_only = True
READER["gcal"].usual = True
READER["gcal"].split_from = "events"
READER["events"].writes = ("cal",)


def test_what_writes_needs_a_service_that_can_be_written_to() -> None:
    p = Planner(InstanceConfig("t"), READER, lambda _name: ("links",))
    assert p.turn_on("events").on == ("google", "gcal", "tasks", "events")  # links won't do
    p = Planner(InstanceConfig("t"), READER, lambda _name: ("links", "dav", "tasks"))
    assert p.turn_on("events").on == ("events",)
    assert needs_of("events", READER, {"links"}) == ["gcal", "tasks"]


def test_a_saved_list_gains_the_half_split_off_when_what_it_needs_is_there() -> None:
    assert with_split(["google", "tasks", "events"], READER) == [
        "google",
        "tasks",
        "gcal",
        "events",
    ]
    assert with_split(["dav", "tasks", "events"], READER) == ["dav", "tasks", "events"]
    # a list from before, with the whole of it off, under a template that now names both
    assert with_split(["google", "gcal"], READER, ("events",), ("events",)) == ["google"]
    # one that names it says so itself
    assert with_split(["google", "events"], READER, ("gcal",), ("gcal",)) == ["google", "events"]


@pytest.mark.parametrize("template", [("google", "gcal", "tasks", "events"), ("google",)])
@pytest.mark.parametrize(
    "wanted",
    [
        {"google", "gcal", "tasks", "events"},
        {"google", "gcal", "tasks"},
        {"google", "dav", "tasks", "events"},
        {"google", "tasks"},
        {"dav", "tasks", "events"},
    ],
)
def test_a_choice_of_either_half_is_the_same_once_saved(
    template: tuple[str, ...], wanted: set[str]
) -> None:
    p = Planner(InstanceConfig("t"), READER, lambda _name: template)
    for name in ("google", "gcal", "dav", "tasks", "events"):
        p._set(name, name in wanted, set(p.base()))
    saved = Planner(p.as_config(), READER, lambda _name: template)
    assert set(saved.chosen()) == wanted
