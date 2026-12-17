"""F101m (Michael, 2026-12-16): "When doing audio transcription, Themi always decides that my
wife Erin is Aaron." The transcriber is told the household's names, and one that sounds like a
person here is written as theirs."""

from __future__ import annotations

import pytest

from tests.scenarios.harness import Scenario
from themi.accounts import SYSTEM
from themi.ai.adapters._common import TRANSCRIBE_PROMPT, transcribe_prompt
from themi.ai.name_sounds import GROUPS, alikes
from themi.core import keys
from themi.core.heard_names import as_this_household_says, names_to_hear


async def heard(scenario: Scenario, said: str) -> str:
    """What the conversation's model is given for a voice note heard as `said`."""
    scenario.primary.queue_transcription(said)
    scenario.primary.queue_text("OK.")
    await scenario.voice("Husband", b"OggS")
    return scenario.primary.requests[-1].messages[0].text.rpartition("says:\n")[2]


async def test_my_wife_erin_isnt_aaron(scenario: Scenario) -> None:
    said = await heard(scenario, "Remind my wife Aaron to call Aaron's vet")
    assert said == "Remind my wife Erin to call Erin's vet"
    transcribe = scenario.primary.requests[0]
    assert transcribe.op == "transcribe" and {"Erin", "Husband"} <= set(transcribe.names)
    texts = [m.text for m in scenario.app.store.recent_messages(scenario.member("Husband").id)]
    assert said in texts  # kept as it was meant, not as it was misheard


async def test_an_aaron_they_told_themi_of_stays(scenario: Scenario) -> None:
    husband = scenario.member("Husband")
    memory = scenario.app.services.get(keys.memory)
    memory.remember(husband, "work", "Aaron is a coworker.", scope="member")
    assert await heard(scenario, "Lunch with Aaron on Friday") == "Lunch with Aaron on Friday"


@pytest.mark.parametrize("said", ["The weather in Iran", "an aaronic blessing", "Ask Susan"])
def test_other_words_are_left_alone(scenario: Scenario, said: str) -> None:
    assert as_this_household_says(scenario.app.services, scenario.member("Erin"), said) == said


def test_the_names_are_the_people_then_devices_and_places(scenario: Scenario) -> None:
    store, erin = scenario.app.store, scenario.member("Erin")
    store.add_device(SYSTEM, "catgenie", "SFU8011679", "Whoosh - SFU8011679h", "litter_box")
    memory = scenario.app.services.get(keys.memory)
    memory.places.save(erin, "Stanford", "300 Pasteur Dr, Palo Alto")
    names = names_to_hear(scenario.app.services, erin)
    assert names[: len(store.list_members())] == tuple(m.name for m in store.list_members())
    assert names[-2:] == ("Whoosh", "Stanford")


def test_the_hint_names_what_its_taken_for() -> None:
    assert transcribe_prompt() == TRANSCRIBE_PROMPT
    hint = transcribe_prompt(("Erin", "Whoosh"))
    assert hint.startswith(TRANSCRIBE_PROMPT)
    assert "names are: Erin, Whoosh." in hint and '("Erin" as "Aaron")' in hint


def test_no_name_is_in_two_groups() -> None:
    every = [name.casefold() for group in GROUPS for name in group]
    assert len(every) == len(set(every))
    assert alikes("erin")[0] == "Aaron" and alikes("Whoosh") == ()
