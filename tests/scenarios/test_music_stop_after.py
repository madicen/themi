"""MU1 (the Themi Spotify Playback Controls Plan): "stop after this song". Themi watches the
player near the song's end and pauses when the song changes, the next one sought back to its
start; nothing is said when it works. The fake Spotify's player moves with the frozen clock.
The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import httpx
import pytest

from tests.fakes.spotify import FakeSpotify
from tests.scenarios.harness import Scenario
from tests.scenarios.test_body_double import link_spotify
from themi import clock
from themi.core import keys
from themi_home.music import Music

PLAYER = "GET /v1/me/player"


@pytest.fixture
async def spotify(
    scenario: Scenario, site: httpx.AsyncClient, fake_spotify: FakeSpotify
) -> FakeSpotify:
    await link_spotify(scenario, site, fake_spotify)
    fake_spotify.add_device("Erin's iPhone", active=True, kind="Smartphone")
    return fake_spotify


def music(scenario: Scenario) -> Music:
    return scenario.app.services.get(keys.music)


async def run_for(scenario: Scenario, seconds: int) -> None:
    """Let `seconds` pass a second at a time, the scheduler ticking every 15 s, so the
    watcher's waits (`clock.sleep`) and the queued job both run as they would."""
    for second in range(1, seconds + 1):
        clock.advance(timedelta(seconds=1))
        for _ in range(30):
            await asyncio.sleep(0)
        if second % 15 == 0:
            await scenario.run_jobs()
            for _ in range(30):
                await asyncio.sleep(0)


async def settled(check: object, turns: int = 20_000) -> bool:
    """Yield to the watcher until `check()` holds: what it does after a read (a message
    through the outbox) takes more turns of the loop on a slower machine (CI)."""
    for _ in range(turns):
        if check():  # type: ignore[operator]
            return True
        await asyncio.sleep(0)
    return bool(check())  # type: ignore[operator]


def watch(scenario: Scenario) -> dict:
    row = scenario.app.db.one("SELECT * FROM music_watches ORDER BY id DESC LIMIT 1")
    assert row is not None
    return row


async def ask(scenario: Scenario, songs: int | None = None) -> list[str]:
    scenario.primary.queue_tool_call("stop_music_after", {"songs": songs or 1})
    return await scenario.say("Erin", "stop after this song")


async def test_stop_after_this_song(scenario: Scenario, spotify: FakeSpotify) -> None:
    spotify.play_songs(("Cardigan", 239), ("Willow", 214), at=120)
    asked_at = clock.now()
    assert await ask(scenario) == ["OK, I'll stop after Cardigan, about 2 minutes."]
    before = len(scenario.inbox("Erin"))
    reads = spotify.calls.count(PLAYER)
    await run_for(scenario, 100)
    assert spotify.pauses == []  # nothing before the boundary
    assert spotify.calls.count(PLAYER) - reads <= 5  # the scheduler holds it far from the end
    await run_for(scenario, 30)
    ((paused_at, song),) = spotify.pauses
    assert song == "Willow"  # just after the boundary
    assert timedelta(seconds=119) <= paused_at - asked_at <= timedelta(seconds=121)
    assert [(s, p) for _, s, p in spotify.seeks] == [("Willow", 0)]
    assert spotify.paused and spotify.progress_ms() == 0
    assert watch(scenario)["status"] == "done"
    assert scenario.inbox("Erin")[before:] == []  # nothing said
    reads = spotify.calls.count(PLAYER)
    await run_for(scenario, 120)
    assert spotify.calls.count(PLAYER) == reads  # no polling without a watch


async def test_after_the_next_two_songs(scenario: Scenario, spotify: FakeSpotify) -> None:
    spotify.play_songs(("Cardigan", 239), ("Willow", 214), ("Exile", 285), at=200)
    assert await ask(scenario, 2) == ["OK, I'll stop after 2 more songs, Cardigan first."]
    await run_for(scenario, 60)
    assert spotify.pauses == [] and spotify.now_playing() == "Willow"
    await run_for(scenario, 200)
    ((_, song),) = spotify.pauses
    assert song == "Exile"


async def test_a_seek_works_the_end_out_again(scenario: Scenario, spotify: FakeSpotify) -> None:
    spotify.play_songs(("Cardigan", 239), ("Willow", 214), at=120)
    await ask(scenario)
    await run_for(scenario, 10)
    spotify.seek_to(30)  # back to the start of the chorus: 209 s left
    await run_for(scenario, 120)
    assert spotify.pauses == []
    await run_for(scenario, 100)
    ((_, song),) = spotify.pauses
    assert song == "Willow"


async def test_a_skip_follows_the_new_song(scenario: Scenario, spotify: FakeSpotify) -> None:
    spotify.play_songs(("Cardigan", 239), ("Willow", 214), ("Exile", 285), at=120)
    await ask(scenario)
    await run_for(scenario, 100)  # near the end, watched every few seconds
    spotify.skip()  # Willow from its start, with Cardigan 19 s from its end
    await run_for(scenario, 20)
    assert spotify.pauses == []
    assert watch(scenario)["track_name"] == "Willow"
    await run_for(scenario, 200)
    ((_, song),) = spotify.pauses
    assert song == "Exile"


async def test_a_long_pause_drops_the_watch_quietly(
    scenario: Scenario, spotify: FakeSpotify
) -> None:
    spotify.play_songs(("Cardigan", 239), ("Willow", 214), at=120)
    await ask(scenario)
    before = len(scenario.inbox("Erin"))
    await run_for(scenario, 100)
    spotify.pause_here()
    await run_for(scenario, 3 * 3600)
    assert watch(scenario)["status"] == "dropped"
    assert scenario.inbox("Erin")[before:] == []
    reads = spotify.calls.count(PLAYER)
    spotify.resume()
    await run_for(scenario, 60)
    assert spotify.pauses == [] and spotify.calls.count(PLAYER) == reads


async def test_paused_a_while_then_played_still_stops(
    scenario: Scenario, spotify: FakeSpotify
) -> None:
    spotify.play_songs(("Cardigan", 239), ("Willow", 214), at=120)
    await ask(scenario)
    await run_for(scenario, 100)
    spotify.pause_here()
    await run_for(scenario, 600)
    spotify.resume()
    await run_for(scenario, 30)
    ((_, song),) = spotify.pauses
    assert song == "Willow"


async def test_a_restart_arms_the_watch_again(scenario: Scenario, spotify: FakeSpotify) -> None:
    spotify.play_songs(("Cardigan", 239), ("Willow", 214), at=120)
    await ask(scenario)
    await run_for(scenario, 100)  # being read now
    for task in list(music(scenario)._watching.values()):
        task.cancel()  # Themi stops
    for _ in range(30):
        await asyncio.sleep(0)
    scenario.app.db.execute("DELETE FROM job_queue WHERE kind = 'music.watch'")
    assert music(scenario)._watching == {}
    await scenario.run_periodic("music.rearm")  # a minute after it starts again
    await run_for(scenario, 30)
    ((_, song),) = spotify.pauses
    assert song == "Willow"


async def test_spotify_not_answering_drops_it_with_one_message(
    scenario: Scenario, spotify: FakeSpotify
) -> None:
    spotify.play_songs(("Cardigan", 239), ("Willow", 214), at=200)
    await ask(scenario)
    spotify.down = 5
    await run_for(scenario, 30)
    assert await settled(lambda: watch(scenario)["status"] == "dropped")
    assert scenario.inbox("Erin")[-1] == (
        "Spotify stopped answering, so I couldn't stop the music after Cardigan."
    )
    assert spotify.pauses == []


async def test_nothing_playing(scenario: Scenario, spotify: FakeSpotify) -> None:
    assert await ask(scenario) == ["Nothing's playing on Spotify right now."]
    assert scenario.app.db.one("SELECT * FROM music_watches") is None


async def test_paused_counts_as_nothing_playing(scenario: Scenario, spotify: FakeSpotify) -> None:
    spotify.play_songs(("Cardigan", 239), at=120)
    spotify.pause_here()
    assert await ask(scenario) == ["Nothing's playing on Spotify right now."]


async def test_not_linked(scenario: Scenario, fake_spotify: FakeSpotify) -> None:
    scenario.primary.queue_tool_call("stop_music_after", {"songs": 1})
    scenario.primary.queue_text("Spotify isn't linked for you yet.")
    await scenario.say("Erin", "stop after this song")
    told = str(scenario.primary.requests[-1].messages[-1])  # the tool's answer to the model
    assert "Spotify isn't linked for you yet" in told
    assert scenario.app.db.one("SELECT * FROM music_watches") is None


async def test_a_free_account(
    scenario: Scenario, site: httpx.AsyncClient, fake_spotify: FakeSpotify
) -> None:
    fake_spotify.premium = False
    await link_spotify(scenario, site, fake_spotify)
    fake_spotify.play_songs(("Cardigan", 239), at=120)
    assert await ask(scenario) == ["Stopping after a song needs Spotify Premium."]
    assert scenario.app.db.one("SELECT * FROM music_watches") is None


async def test_a_new_ask_replaces_the_old(scenario: Scenario, spotify: FakeSpotify) -> None:
    spotify.play_songs(("Cardigan", 239), ("Willow", 214), ("Exile", 285), at=120)
    await ask(scenario, 3)
    await ask(scenario)
    rows = scenario.app.db.query("SELECT status, songs_left FROM music_watches ORDER BY id")
    assert [(r["status"], r["songs_left"]) for r in rows] == [("replaced", 3), ("active", 1)]
    await run_for(scenario, 130)
    ((_, song),) = spotify.pauses
    assert song == "Willow"


async def test_never_mind_keep_playing(scenario: Scenario, spotify: FakeSpotify) -> None:
    spotify.play_songs(("Cardigan", 239), ("Willow", 214), at=120)
    await ask(scenario)
    scenario.primary.queue_tool_call("cancel_music_watch", {})
    assert await scenario.say("Erin", "never mind, keep playing") == ["OK, I'll leave it playing."]
    await run_for(scenario, 150)
    assert spotify.pauses == [] and spotify.now_playing() == "Willow"
    assert watch(scenario)["status"] == "cancelled"
    scenario.primary.queue_tool_call("cancel_music_watch", {})
    assert await scenario.say("Erin", "never mind") == [
        "There's no stop waiting, so the music plays on."
    ]


async def test_a_long_wait_says_a_clock_time(scenario: Scenario, spotify: FakeSpotify) -> None:
    spotify.play_songs(("Symphony No. 9", 70 * 60), at=60)
    (said,) = await ask(scenario)
    end = clock.now() + timedelta(minutes=69)
    assert isinstance(end, datetime)
    assert said.startswith("OK, I'll stop after Symphony No. 9, at about ")
    assert said.endswith(":09.")  # 9:00 am Pacific plus 69 minutes is 10:09


async def test_the_watch_is_dropped_only_once_its_message_is_out(
    scenario: Scenario, spotify: FakeSpotify, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CI (2026-12-04): the watch read `dropped` while its message was still on its way, so
    a check in between saw no message. Dropped means said."""
    outbox = scenario.app.services.outbox
    real_send = outbox.send
    seen: list[str] = []

    async def send(*args: object, **kwargs: object) -> object:
        seen.append(watch(scenario)["status"])
        return await real_send(*args, **kwargs)  # type: ignore[arg-type]

    spotify.play_songs(("Cardigan", 239), ("Willow", 214), at=200)
    await ask(scenario)
    monkeypatch.setattr(outbox, "send", send)
    spotify.down = 5
    await run_for(scenario, 30)
    assert await settled(lambda: watch(scenario)["status"] == "dropped")
    assert seen == ["active"]
