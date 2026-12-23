"""WS7: the Talks page: a card per talk with where it stands, a filter by status, next steps
ticked and kept, a talk picked up in chat or marked done, and one started from the page."""

from __future__ import annotations

import httpx

from tests.fixtures.web import csrf_of, flash, sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_talks import OPTIONS, actions_offered, talk_row
from themi.core import keys
from themi.standard.talks import Talks


def talks(scenario: Scenario) -> Talks:
    return scenario.app.services.get(keys.talks)


async def post(site: httpx.AsyncClient, path: str, **data: str) -> httpx.Response:
    csrf = csrf_of((await site.get("/talks")).text)
    return await site.post(path, data={"csrf": csrf, **data})


async def test_a_card_says_where_it_stands_and_opens_side_by_side(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await actions_offered(scenario)
    talk_id = talk_row(scenario)["id"]
    await sign_in(scenario, site, "Erin")
    page = (await site.get(f"/talks?open={talk_id}")).text
    card = page[page.index(f'id="talk-{talk_id}"') :]
    assert '<span class="chip info">Going on</span>' in card
    assert f"Chose {OPTIONS[0]}; 3 next steps" in card  # the one Themi can't do is left out
    assert '<div class="talk-parts">' in card and "<details open>" in card[:80]
    assert f'<li class="chosen">{OPTIONS[0]} <span class="chip good">Chosen</span></li>' in card
    assert "A basket with a lid, by the door" in card  # Settled
    assert 'action="/talks/' in card and "Pick it up in chat" in card and "Mark it done" in card


async def test_the_filter_by_status(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    talks(scenario).start(erin, "the pacifiers")
    talks(scenario).start(erin, "the school run")  # pauses the pacifiers
    await sign_in(scenario, site, "Erin")
    paused = (await site.get("/talks?show=paused")).text
    assert "the pacifiers" in paused and "the school run" not in paused
    assert (
        '<a href="/talks?show=paused" aria-current="true">Paused <span class="count">1</span>'
        in paused
    )
    going = (await site.get("/talks?show=open")).text
    assert "the school run" in going and "the pacifiers" not in going
    assert "No talks done." in (await site.get("/talks?show=done")).text


async def test_a_next_step_ticked_and_kept(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await actions_offered(scenario)
    talk_id = talk_row(scenario)["id"]
    await sign_in(scenario, site, "Erin")
    edits_before = len(scenario.edits("Erin"))
    response = await post(site, f"/talks/{talk_id}/steps/1")
    assert response.headers["location"] == f"/talks?open={talk_id}#talk-{talk_id}"
    assert talks(scenario).get(talk_id).actions[1].get("ticked") is True
    assert len(scenario.edits("Erin")) == edits_before + 1  # the card in chat follows
    page = (await site.get(response.headers["location"])).text
    assert 'class="step ticked-to-do" aria-pressed="true">A task for both' in page
    await post(site, f"/talks/{talk_id}/steps/1")
    assert not talks(scenario).get(talk_id).actions[1].get("ticked")


async def test_picking_it_up_goes_back_to_that_talk_in_chat(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    first = talks(scenario).start(erin, "the pacifiers")
    talks(scenario).start(erin, "the school run")
    await sign_in(scenario, site, "Erin")
    response = await post(site, f"/talks/{first.id}/pick-up")
    assert talks(scenario).get(first.id).status == "open"
    current = talks(scenario).current(erin)
    assert current is not None and current.id == first.id
    assert scenario.inbox("Erin")[-1] == "Back to the pacifiers. Where were we?"
    page = await flash(site, response.headers["location"])  # no website chat: Telegram
    assert "Back to the pacifiers: Themi asked in chat where you were." in page


async def test_marking_it_done(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    talk = talks(scenario).start(erin, "the pacifiers")
    other = talks(scenario).start(erin, "the school run")
    await sign_in(scenario, site, "Erin")
    response = await post(site, f"/talks/{talk.id}/done")
    assert talks(scenario).get(talk.id).status == "done"
    assert talks(scenario).get(other.id).status == "open"  # the one going on carries on
    assert "Talked about the pacifiers." in scenario.inbox("Erin")[-1]
    page = await flash(site, response.headers["location"])
    assert "Done: the pacifiers. Themi sent the summary." in page
    again = await post(site, f"/talks/{talk.id}/done")
    assert "done already" in await flash(site, again.headers["location"])


async def test_starting_one_from_the_page(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await sign_in(scenario, site, "Erin")
    response = await post(site, "/talks/start", topic="whether to switch schools")
    current = talks(scenario).current(scenario.member("Erin"))
    assert current is not None and current.topic == "whether to switch schools"
    assert "What's going on with it?" in scenario.inbox("Erin")[-1]
    assert "Started a talk about whether to switch schools." in await flash(
        site, response.headers["location"]
    )


async def test_someone_elses_talk_isnt_theirs_to_change(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    his = talks(scenario).start(scenario.member("Husband"), "his secret project")
    await sign_in(scenario, site, "Erin")
    for path in (f"/talks/{his.id}/done", f"/talks/{his.id}/pick-up", f"/talks/{his.id}/steps/0"):
        response = await post(site, path)
        assert "isn&#39;t one of yours" in await flash(site, response.headers["location"])
    assert talks(scenario).get(his.id).status == "open"
