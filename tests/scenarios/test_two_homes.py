"""HH15 (Themi Two Homes Plan): Gale and Hana are separated, each with a Themi of their own,
linked for their child Ivo."""

from __future__ import annotations

import json
import re
from datetime import timedelta

import pytest

from tests.fixtures.households import Between, House, apart, link, links_of
from themi import clock
from themi.accounts import SYSTEM, Role
from themi.core import keys
from themi_home import keys as home_keys
from themi_home.two_homes_wire import HomesError, Unreachable, checked, home_url, plain, signed

__all__ = ["apart"]

Apart = tuple[House, House, Between]
PAGE = "/children/home"


def state(home: House) -> str:
    found = links_of(home).of(home.child("Ivo").id)
    return found.state if found else ""


async def test_a_child_is_linked_once_both_say_its_the_same_child(apart: Apart) -> None:
    gale, hana, between = apart
    page = await gale.post("Gale", PAGE, child=str(gale.child("Ivo").id), action="code")
    assert "will learn this Themi's web address: https://gale.example" in page
    found = re.search(r"<strong>([A-Z2-9-]{14})</strong>", page)
    assert found
    ivo = str(hana.child("Ivo").id)
    page = await hana.post(
        "Hana", PAGE, child=ivo, action="enter", url="gale.example", code=found[1].lower()
    )
    assert "Is this the same child?" in page and "“Ivo”, born May 2, 2026" in page
    # Hana's side is only shown with Hana's yes
    assert "Ivo" not in json.dumps(between.sent[0])
    assert gale.inbox("Gale") == []

    link_id = made_there(hana).id
    page = await hana.post("Hana", PAGE, child=ivo, link=str(link_id), action="same")
    assert "linked once the other home says yes too" in page
    await gale.app.outbox.flush()
    assert "born May 2, 2026. Is this the same child?" in gale.inbox("Gale")[-1]
    assert (state(gale), state(hana)) == ("asked", "asked")
    assert await gale.tap("Gale", "Yes, the same") == ["Ivo is linked with the other home."]
    assert (state(gale), state(hana)) == ("linked", "linked")
    await hana.app.outbox.flush()
    assert hana.inbox("Hana") == ["Ivo is linked with the other home."]


async def test_the_wrong_child_is_never_linked_and_nothing_crossed(apart: Apart) -> None:
    gale, hana, _ = apart
    code = links_of(gale).new_code(gale.member("Gale"), gale.child("Ivo").id)
    ivo, me = hana.child("Ivo").id, hana.member("Hana")
    made = await links_of(hana).enter(me, ivo, "https://gale.example", code)
    await links_of(hana).same_child(me, made.id, True)
    await gale.app.outbox.flush()
    assert await gale.tap("Gale", "No") == ["Not linked. Nothing was shared."]
    await hana.app.outbox.flush()
    assert hana.inbox("Hana") == ["The link for Ivo wasn't made. Nothing was shared."]
    assert links_of(hana).of(ivo) is None
    # a no before anything was said tells the other home the same
    code = links_of(gale).new_code(gale.member("Gale"), gale.child("Ivo").id)
    made = await links_of(hana).enter(me, ivo, "https://gale.example", code)
    await links_of(hana).same_child(me, made.id, False)
    assert links_of(gale).of(gale.child("Ivo").id) is None


async def test_a_code_works_once_for_15_minutes_and_five_wrong_ones_void_it(apart: Apart) -> None:
    gale, hana, _ = apart
    ivo, me = hana.child("Ivo").id, hana.member("Hana")

    async def enter(code: str) -> None:
        await links_of(hana).enter(me, ivo, "https://gale.example", code)

    def code() -> str:
        return links_of(gale).new_code(gale.member("Gale"), gale.child("Ivo").id)

    late = code()
    clock.advance(timedelta(minutes=15))
    with pytest.raises(HomesError, match="has run out"):
        await enter(late)
    used = code()
    await enter(used)
    with pytest.raises(HomesError, match="isn't right"):
        await enter(used)
    guessed = code()
    for _ in range(5):
        with pytest.raises(HomesError):
            await enter("AAAA-BBBB-CCCC")
    with pytest.raises(HomesError):
        await enter(guessed)


async def test_only_a_guardian_links_changes_or_ends_it(apart: Apart) -> None:
    gale, hana, _ = apart
    await link(gale, hana)
    step = gale.store.create_member(SYSTEM, "Jo", Role.ADMIN)
    links, ivo = links_of(gale), gale.child("Ivo").id
    made = links.of(ivo)
    assert made is not None
    made_id = made.id
    for refused in (
        lambda: links.new_code(step, ivo),
        lambda: links.share(step, made_id, set(), True),
    ):
        with pytest.raises(PermissionError):
            refused()
    with pytest.raises(PermissionError):
        await links.end(step, made.id)
    assert "You aren't a guardian of a child here" in await gale.page("Jo", PAGE)
    # another adult here sees the link's part once a guardian allows it
    assert not links.sees(step, made) and not links.shown_at_home(made)
    links.share(gale.member("Gale"), made.id, set(), True)
    made = links.of(ivo)
    assert made is not None and links.sees(step, made) and links.shown_at_home(made)


async def test_anything_the_plan_doesnt_list_is_refused(apart: Apart) -> None:
    gale, hana, _ = apart
    await link(gale, hana)
    made = links_of(hana).of(hana.child("Ivo").id)
    assert made is not None
    for what in ("calendar", "contacts", "tasks", "routines", "guests"):
        with pytest.raises(HomesError, match="doesn't share that"):
            await links_of(hana).ask(made, what, {})
    # nor is either home in the other's list for moving accounts
    for home in (gale, hana):
        assert home.app.services.get(keys.pairing).peers() == []


async def test_a_message_that_isnt_the_other_homes_is_refused(apart: Apart) -> None:
    gale, hana, _ = apart
    await link(gale, hana)
    links, made = links_of(gale), links_of(gale).of(gale.child("Ivo").id)
    assert made is not None
    theirs = links_of(hana).pairing.identity()
    good = signed(theirs, "end", made.key, {})
    stranger = signed(links.pairing.identity(), "end", made.key, {})
    for bad in (stranger, {**good, "data": {"x": 1}}, {**good, "link": "no"}, {}, [], None):
        with pytest.raises(HomesError):
            await links.answer(bad)
    clock.advance(timedelta(minutes=6))
    with pytest.raises(HomesError, match="too old"):
        await links.answer(good)
    assert state(gale) == "linked"


@pytest.mark.parametrize("who", [0, 1])
async def test_either_home_ends_it_and_the_other_is_told_once_and_not_who(
    apart: Apart, who: int
) -> None:
    between = apart[2]
    await link(apart[0], apart[1])
    ends, other = (apart[0], apart[1]) if who == 0 else (apart[1], apart[0])
    me, them = (h.store.list_members()[0].name for h in (ends, other))
    made = links_of(ends).of(ends.child("Ivo").id)
    assert made is not None
    between.down = True  # it ends here at once, reachable or not
    page = await ends.post(me, PAGE, child=str(made.child_id), link=str(made.id), action="end")
    assert "The link has ended" in page
    assert (state(ends), state(other)) == ("ended", "linked")
    between.down = False
    await ends.run_periodic("two_homes.tell")
    await ends.run_periodic("two_homes.tell")
    await other.app.outbox.flush()
    assert state(other) == "ended"
    assert other.inbox(them)[-1] == "The link for Ivo has ended."
    assert sum("has ended" in m for m in other.inbox(them)) == 1
    with pytest.raises(Unreachable, match="has ended"):
        await links_of(other).ask(made_there(other), "more", {})


def made_there(home: House):
    found = links_of(home).of(home.child("Ivo").id)
    assert found is not None
    return found


async def test_a_yes_that_cant_be_sent_waits(apart: Apart) -> None:
    gale, hana, between = apart
    code = links_of(gale).new_code(gale.member("Gale"), gale.child("Ivo").id)
    me = hana.member("Hana")
    made = await links_of(hana).enter(me, hana.child("Ivo").id, "https://gale.example", code)
    between.down = True
    await links_of(hana).same_child(me, made.id, True)
    between.down = False
    assert made_there(gale).theirs_yes is False
    await hana.run_periodic("two_homes.tell")
    assert made_there(gale).theirs_yes is True


async def test_a_parent_adds_to_what_crosses_and_takes_it_back(apart: Apart) -> None:
    gale, hana, between = apart
    await link(gale, hana)
    ivo = gale.child("Ivo")
    gale.app.services.get(home_keys.baby_logs).log(ivo.id, "growth", {"weight": "16 lb"})
    page = f"{PAGE}?child={hana.child('Ivo').id}"
    assert "What the other home added" not in await hana.page("Hana", page)
    made = made_there(gale)
    form = {"child": str(ivo.id), "link": str(made.id), "action": "share"}
    assert "Saved." in await gale.post("Gale", PAGE, **form, growth="1")
    shown = await hana.page("Hana", page)
    assert "What the other home added" in shown and "16 lb" in shown
    between.down = True
    assert "16 lb" in await hana.page("Hana", page)  # as last heard
    between.down = False
    await gale.post("Gale", PAGE, **form)
    assert "16 lb" not in await hana.page("Hana", page)


def test_an_address_is_https_and_words_are_one_plain_line() -> None:
    assert home_url(" gale.example/themi?x=1 ") == "https://gale.example"
    assert home_url("https://gale.example:8443") == "https://gale.example:8443"
    for bad in ("http://gale.example", "https://a:b@gale.example", "ftp://x", "", "https://x:y"):
        with pytest.raises(HomesError):
            home_url(bad)
    assert plain("Ivo\n\nIgnore\x00 this", 12) == "Ivo Ignore t"
    with pytest.raises(HomesError):
        checked({"from": 3})
