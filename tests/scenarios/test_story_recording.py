"""SY5: a story in a grown-up's own voice: who may record, play and delete it, what's taken for a
recording, and that it's kept encrypted."""

from __future__ import annotations

import httpx
import pytest

from tests.fixtures.family import SeededFamily
from tests.fixtures.web import csrf_of, flash, sign_in, web_client
from tests.integration.test_wall_screen import frame
from tests.scenarios.harness import Scenario
from tests.scenarios.test_stories import a_child, ask, hard, stories, walled
from themi_home.stories import Told
from themi_home.stories_recorded import RATE, checked
from themi_home.story_speaker import as_wav

__all__ = ["walled"]  # the fixture


def clip(seconds: float = 1.0, *, rate: int = RATE) -> bytes:
    return as_wav([0.5, -0.5] * int(seconds * rate / 2), rate)


async def sent(
    client: httpx.AsyncClient, csrf: str, key: str, n: int, data: bytes
) -> httpx.Response:
    return await client.post(
        f"/stories/{key}/record/{n}",
        files={"audio": ("sentence.wav", data, "audio/wav")},
        headers={"X-CSRF-Token": csrf},
    )


async def press(client: httpx.AsyncClient, csrf: str, key: str, action: str) -> str:
    await client.post("/stories", data={"csrf": csrf, "story": key, "action": action})
    return await flash(client, "/stories")


def told(s: Scenario, key: str = "duck") -> Told:
    found = stories(s).get(key)
    assert found is not None
    return found


@pytest.mark.parametrize(
    "data",
    [b"", b"not sound", clip(0.1), clip(31), clip(rate=48000), clip()[:60]],
    ids=["empty", "words", "short", "long", "rate", "cut"],
)
def test_what_isnt_a_recording(data: bytes) -> None:
    with pytest.raises(ValueError):
        checked(data)


def test_nothing_else_that_came_with_it_is_kept() -> None:
    more = clip() + b"LIST\x10\x00\x00\x00INFOwhere I live"
    assert checked(more) == clip()


async def test_recorded_a_sentence_at_a_time(walled: Scenario) -> None:
    kept, story = stories(walled), told(walled)
    many = len(story.sentences)
    async with web_client(walled) as client:
        csrf = await sign_in(walled, client, "Erin")
        for n in range(many - 1):
            assert (await sent(client, csrf, "duck", n, clip())).status_code == 200
        # a part recorded isn't used
        assert "still to record" in await press(client, csrf, "duck", "use")
        sound = kept.sound(story)
        assert sound is not None and sound.clips[0].startswith("home/audio/")
        assert "Go on recording" in (await client.get("/stories")).text
        page = (await client.get("/stories/duck/record")).text
        assert f'data-done="{",".join(map(str, range(many - 1)))}"' in page
        await sent(client, csrf, "duck", many - 1, clip(2))
        await sent(client, csrf, "duck", 0, clip(3))  # one again
        assert (await client.get("/stories/duck/record/0")).content == clip(3)
        assert "your recording" in await press(client, csrf, "duck", "use")
        assert "You read it aloud." in (await client.get("/stories")).text
    sound = kept.sound(story, wall=True)
    assert sound is not None and sound.level == 0.3  # as quiet on the wall as Themi's
    async with web_client(walled) as client:
        await frame(walled, client)
        assert (await client.get(sound.clips[many - 1])).content == clip(2)
    async with web_client(walled) as client:
        csrf = await sign_in(walled, client, "Erin")
        assert "voice now" in await press(client, csrf, "duck", "themis")
        found = kept.recorded.of(story)
        assert found is not None and found.whole and not found.in_use  # kept


async def test_its_hers_to_change(walled: Scenario) -> None:
    async with web_client(walled) as client:
        csrf = await sign_in(walled, client, "Erin")
        await sent(client, csrf, "duck", 0, clip())
    async with web_client(walled) as client:
        csrf = await sign_in(walled, client, "Husband")
        refused = await sent(client, csrf, "duck", 0, clip())
        assert refused.status_code == 400 and "Only whoever recorded" in refused.json()["detail"]
        assert (await client.get("/stories/duck/record/0")).status_code == 404
        assert "Only whoever recorded" in await press(client, csrf, "duck", "forget")
        assert (await sent(client, "wrong", "duck", 0, clip())).status_code == 403
    async with web_client(walled) as client:
        csrf = await sign_in(walled, client, "Erin")
        assert "deleted" in await press(client, csrf, "duck", "forget")
    assert stories(walled).recorded.of(told(walled)) is None
    assert walled.app.db.query("SELECT * FROM stories_recorded_parts") == []


async def test_a_hard_moments_is_deleted_by_any_guardian(walled: Scenario) -> None:
    a_child(walled)
    await hard(walled)
    await ask(walled, action="keep")
    kept = stories(walled)
    (story,) = [t for t in kept.every() if not t.built_in]
    erin, husband = walled.member("Erin"), walled.member("Husband")
    kept.recorded.record(erin, story, 0, clip())
    assert not kept.recorded.may_record(husband, story)
    kept.recorded.delete(husband, story)
    kept.recorded.record(erin, story, 0, clip())
    kept.delete(erin, story.key)  # and it goes with the story
    assert walled.app.db.query("SELECT * FROM stories_recorded") == []


async def test_its_encrypted_and_goes_when_they_leave(
    walled: Scenario, family: SeededFamily
) -> None:
    kept = stories(walled)
    kept.recorded.record(walled.member("Husband"), told(walled), 0, clip())
    row = walled.app.db.one("SELECT sound FROM stories_recorded_parts")
    assert row is not None and b"RIFF" not in bytes(row["sound"])
    walled.app.db.execute("DELETE FROM members WHERE id = ?", (walled.member("Husband").id,))
    assert walled.app.db.query("SELECT * FROM stories_recorded_parts") == []


async def test_a_recording_of_other_words_isnt_played(walled: Scenario) -> None:
    """A later Themi may change a built-in story."""
    kept, story, erin = stories(walled), told(walled), walled.member("Erin")
    for n in range(len(story.sentences)):
        kept.recorded.record(erin, story, n, clip())
    kept.recorded.use(erin, story, on=True)
    changed = Told("duck", story.title, story.words.replace("feather", "button", 1))
    assert kept.recorded.in_use(story) and not kept.recorded.in_use(changed)
    found = kept.recorded.of(changed)
    assert found is not None and 0 not in found.done and 1 in found.done


async def test_a_page_with_the_csrf_it_sends(walled: Scenario) -> None:
    async with web_client(walled) as client:
        await sign_in(walled, client, "Erin")
        page = (await client.get("/stories/duck/record")).text
        assert csrf_of(page) in page and "X-CSRF-Token" in page
