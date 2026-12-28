"""HH22 (Themi Two Homes Plan, "Ending the link, or never having one"): Hana has no Themi. A page
for her, a dose told in chat, and Gale's own copy of what's kept."""

from __future__ import annotations

import re
from datetime import timedelta
from types import SimpleNamespace

import pytest

from tests.fixtures.households import House, apart, links_of
from tests.fixtures.two_homes import Apart, doses, give, homes, me, meds, save
from tests.fixtures.web import web_client
from tests.scenarios.test_two_homes_days import PAGE, at, days, ivo, monday, set_days
from themi import clock
from themi_home import keys
from themi_home.two_homes_wire import HomesError

__all__ = ["apart", "homes"]

MED = "Tylenol"


@pytest.fixture
def gale(apart: Apart) -> House:
    home = apart[0]
    home.app.services.get(keys.children).turn_on(me(home), ivo(home), "baby")
    save(home, MED, "2.5ml", 6)
    return home


async def made(home: House) -> str:
    """The page's address, as it's shown once."""
    page = await links_page(home, action="card")
    found = re.search(r"/other-home/[\w-]+", page)
    assert found is not None
    return found[0]


async def links_page(home: House, **form: str) -> str:
    from tests.fixtures.web import csrf_of
    from themi.web.auth import WebAuth

    async with web_client(SimpleNamespace(app=home.app)) as site:  # type: ignore[arg-type]
        await site.post(f"/login/{WebAuth(home.store).create_link_token(me(home))}")
        csrf = csrf_of((await site.get("/")).text)
        answer = await site.post(PAGE, data={"csrf": csrf, "child": str(ivo(home)), **form})
        return answer.text


async def there(home: House, path: str, **form: str) -> tuple[int, str]:
    async with web_client(SimpleNamespace(app=home.app)) as site:  # type: ignore[arg-type]
        answer = await (site.post(path, data=form) if form else site.get(path))
        if answer.status_code == 303:
            answer = await site.get(answer.headers["location"])
        return answer.status_code, answer.text


async def test_the_page_has_what_the_other_parent_needs_and_nothing_of_this_home(
    gale: House,
) -> None:
    give(gale, MED)
    set_days(gale)
    status, page = await there(gale, await made(gale))
    assert status == 200
    assert "Tylenol, 2.5ml: last given 9:00" in page and "given at the other home" in page
    assert "with you" in page and "the school gate" in page
    assert "Gale" not in page


async def test_a_dose_logged_there_stops_a_second_one_here(gale: House) -> None:
    path, medicine = await made(gale), str(meds(gale).active(ivo(gale))[0].id)
    _, page = await there(gale, path, medicine=medicine, at="09:00")
    assert "Written down." in page
    assert [d.by_name for d in doses(gale)] == ["the other home"]
    clock.advance(timedelta(hours=2))
    gale.primary.queue_tool_call(
        "log_child",
        {
            "child": "", "kind": "dose", "when": "", "amount": "", "side": "", "diaper": "",
            "medicine": MED, "dose": "2.5ml", "weight": "", "length": "", "note": "",
            "again": False,
        },
    )  # fmt: skip
    gale.primary.queue_text("")
    said = "\n".join(await gale.say("Gale", "Gave him Tylenol"))
    assert "Ivo had Tylenol" in said and "at the other home" in said
    assert len(doses(gale)) == 1


async def test_a_second_dose_there_is_asked_about_and_can_still_be_written_down(
    gale: House,
) -> None:
    path, medicine = await made(gale), str(meds(gale).active(ivo(gale))[0].id)
    give(gale, MED)
    clock.advance(timedelta(hours=1))
    _, page = await there(gale, path, medicine=medicine, at="10:00")
    assert "Ivo had Tylenol 9:00, at the other home" in page and "every 6 hours" in page
    assert len(doses(gale)) == 1
    seen = re.search(r'name="seen" value="(\w+)"', page)
    assert seen is not None
    await there(gale, path, medicine=medicine, at="10:00", seen=seen[1])
    assert len(doses(gale)) == 2
    await gale.app.outbox.flush()
    told = gale.inbox("Gale")[-1]
    assert "two doses of Tylenol too close" in told and "Tell the other home too." in told


async def test_an_ended_link_shows_nothing_and_logs_nothing(gale: House) -> None:
    path, medicine = await made(gale), str(meds(gale).active(ivo(gale))[0].id)
    await gale.post("Gale", PAGE, child=str(ivo(gale)), action="end_card")
    status, page = await there(gale, path)
    assert status == 410 and "This page has ended" in page
    assert "Ivo" not in page and "Tylenol" not in page
    status, _ = await there(gale, path, medicine=medicine, at="09:00")
    assert status == 410 and doses(gale) == []
    assert (await there(gale, "/other-home/not-a-link-at-all-really"))[0] == 410


async def test_a_new_link_ends_the_old_one_and_a_linked_home_needs_none(homes: Apart) -> None:
    gale = homes[0]
    with pytest.raises(HomesError, match="has a Themi"):
        links_of(gale).cards.make(me(gale), ivo(gale))


async def test_the_old_page_ends_with_a_new_one(gale: House) -> None:
    old, new = await made(gale), await made(gale)
    assert (await there(gale, old))[0] == 410 and (await there(gale, new))[0] == 200


async def test_a_dose_told_in_chat_counts(gale: House) -> None:
    gale.primary.queue_tool_call(
        "given_elsewhere", {"child": "", "medicine": "tylenol", "dose": "", "when": "8:30am"}
    )
    gale.primary.queue_text("Written down.")
    await gale.say("Gale", "He had Tylenol at Hana's at 8:30")
    (dose,) = doses(gale)
    assert dose.elsewhere and dose.details["dose"] == "2.5ml"
    asks = meds(gale).too_soon(gale.child("Ivo"), MED, clock.now())
    assert asks is not None and "at the other home" in asks


async def test_a_guardian_gets_a_copy_without_what_he_keeps_to_himself(gale: House) -> None:
    give(gale, MED)
    db = gale.store.db
    for title, scope in (("Swimming things", "family"), ("Crush", "just_me")):
        db.execute(
            "INSERT INTO child_lists (child_id, name, privacy_scope, made_at) VALUES (?, ?, ?, ?)",
            (ivo(gale), title, scope, "2026-10-21T00:00:00+00:00"),
        )
    copy = await gale.page("Gale", f"{PAGE}/copy?child={ivo(gale)}")
    assert "isn't a legal record" in copy and "Tylenol" in copy and "Born 2026-05-02" in copy
    assert "Swimming things" in copy and "Crush" not in copy
    assert "gAAAA" not in copy
    token = (await made(gale)).rsplit("/", 1)[1]
    assert token not in await gale.page("Gale", f"{PAGE}/copy?child={ivo(gale)}")


def test_the_page_calls_the_days_as_they_are_there(gale: House) -> None:
    set_days(gale)
    first = monday()
    clock.advance(at(first, 9) - clock.now())
    card = links_of(gale).cards.card(gale.child("Ivo"))
    assert card.days[0][1].startswith("at the other home")
    assert card.days[7][1].startswith("with you, from 5:00 pm")
    assert days(gale).owner(ivo(gale), first) == days(gale).here
