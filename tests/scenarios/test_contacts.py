"""F66g (Erin's idea #298): Themi looks someone up in a member's own Google contacts, when
that member has turned on Read my contacts and linked Google with it. The clock starts
Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.people_api import FakePeople
from tests.scenarios.harness import Scenario
from tests.scenarios.test_focus import tool_result
from tests.scenarios.test_triage import ERIN, link
from themi.accounts import SYSTEM
from themi.core import keys
from themi_google.connectors.google.oauth import CONTACTS_SCOPE
from themi_google.contacts import ContactsPreferences

HUSBAND = "husband@gmail.com"


def turn_on(scenario: Scenario, name: str = "Erin") -> None:
    scenario.app.store.save_preferences(
        SYSTEM, scenario.member(name).id, ContactsPreferences, read_contacts=True
    )


@pytest.fixture
async def erins_contacts(
    scenario: Scenario, fake_google: FakeGoogle, fake_people: FakePeople, site: httpx.AsyncClient
) -> FakePeople:
    turn_on(scenario)
    await link(scenario, site, fake_google, "Erin", ERIN)
    fake_people.add(ERIN, "Julie Moss", phones=["+1 303 555 0101"], emails=["julie@example.com"],
                    birthday=(3, 4))  # fmt: skip
    fake_people.add(ERIN, "Julian Park", phones=["+1 650 555 0199"])
    fake_people.add(ERIN, "Dr. Patel", phones=["+1 650 555 0123"])
    return fake_people


async def look_up(scenario: Scenario, name: str, said: str, who: str) -> str:
    scenario.primary.queue_tool_call("look_up_contact", {"name": who})
    scenario.primary.queue_text("Here it is.")
    await scenario.say(name, said)
    return tool_result(scenario)


async def test_one_match_gives_their_details(
    scenario: Scenario, erins_contacts: FakePeople
) -> None:
    said = await look_up(scenario, "Erin", "What's Dr. Patel's number?", "Dr. Patel")
    assert "Dr. Patel; phone +1 650 555 0123" in said and "<data" in said
    assert erins_contacts.calls[0][0] == ""  # Google's warm-up search comes first


async def test_two_matches_are_both_named_and_none_says_so(
    scenario: Scenario, erins_contacts: FakePeople
) -> None:
    said = await look_up(scenario, "Erin", "What's Juli's number?", "Juli")
    assert "2 match" in said and "Julie Moss" in said and "Julian Park" in said
    assert "birthday 4 March" in said
    said = await look_up(scenario, "Erin", "and Zed's?", "Zed")
    assert "No contact matches 'Zed'" in said


async def test_rosa_the_plumber_finds_rosa_by_her_name(
    scenario: Scenario, erins_contacts: FakePeople
) -> None:
    """EV: the whole of "Rosa the plumber" matches nobody; her first name does."""
    erins_contacts.add(ERIN, "Rosa Diaz Plumbing", phones=["+1 555 010 2247"])
    said = await look_up(scenario, "Erin", "What's Rosa the plumber's number?", "Rosa the plumber")
    assert "Rosa Diaz Plumbing; phone +1 555 010 2247" in said


async def test_a_member_who_hasnt_turned_it_on_is_told_how(
    scenario: Scenario, erins_contacts: FakePeople, fake_google: FakeGoogle, site: httpx.AsyncClient
) -> None:
    await link(scenario, site, fake_google, "Husband", HUSBAND)
    said = await look_up(scenario, "Husband", "What's Julie's number?", "Julie")
    assert "hasn't turned on Read my contacts" in said
    assert all(address != HUSBAND for _, address in erins_contacts.calls)  # never searched


async def test_only_a_member_who_chose_it_is_asked_for_contacts(
    scenario: Scenario, fake_google: FakeGoogle, fake_people: FakePeople
) -> None:
    google = scenario.app.services.get(keys.google)
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    asked = lambda m: parse_qs(urlsplit(google.link_url(m, "http://x/cb")).query)["scope"][0]  # noqa: E731
    assert CONTACTS_SCOPE not in asked(erin) and CONTACTS_SCOPE not in asked(husband)
    turn_on(scenario)
    assert CONTACTS_SCOPE in asked(erin) and CONTACTS_SCOPE not in asked(husband)


async def test_linked_before_turning_it_on_says_link_again(
    scenario: Scenario, fake_google: FakeGoogle, fake_people: FakePeople, site: httpx.AsyncClient
) -> None:
    await link(scenario, site, fake_google, "Erin", ERIN)
    turn_on(scenario)
    said = await look_up(scenario, "Erin", "What's Julie's number?", "Julie")
    assert "doesn't allow contacts yet" in said
    google = scenario.app.services.get(keys.google)
    [account] = scenario.app.store.linked_accounts(scenario.member("Erin").id)
    assert [n.what for n in google.missing(account)] == ["your contacts"]


async def test_a_reminder_to_text_someone_names_their_number(
    scenario: Scenario, erins_contacts: FakePeople
) -> None:
    scenario.primary.queue_tool_call(
        "add_reminder", {"date": "2026-10-21", "time": "19:00", "text": "Text Dr. Patel"}
    )
    scenario.primary.queue_text("Reminder set for 7 pm.")
    await scenario.say("Erin", "At 7pm, remind me to text Dr. Patel")
    assert '"Text Dr. Patel (+1 650 555 0123)"' in tool_result(scenario)
    scenario.primary.queue_tool_call(
        "add_reminder", {"date": "2026-10-21", "time": "19:30", "text": "Text Juli"}
    )
    scenario.primary.queue_text("Reminder set.")
    await scenario.say("Erin", "At 7:30, remind me to text Juli")
    assert '"Text Juli"' in tool_result(scenario)  # two match: no number


async def test_the_switch_is_in_my_settings(
    scenario: Scenario, fake_google: FakeGoogle, fake_people: FakePeople, site: httpx.AsyncClient
) -> None:
    from tests.fixtures.web import sign_in

    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/settings")).text
    assert "Read my contacts" in page and "nobody else" in page
    erin = scenario.member("Erin")
    before = scenario.app.store.preferences(erin.id, ContactsPreferences)
    assert not before.read_contacts
    form = {"csrf": csrf, "read_contacts": "on", "quiet_start": erin.quiet_start.strftime("%H:%M"),
            "quiet_end": erin.quiet_end.strftime("%H:%M")}  # fmt: skip
    assert (await site.post("/settings", data=form)).status_code == 303
    assert scenario.app.store.preferences(erin.id, ContactsPreferences).read_contacts
