"""Their own music on Spotify (BD5b): "play my focus playlist", "pause the music".

Playing is a side effect, so it goes through the trust tiers: a "music" category,
automatic to start (done, then told). A person's own link only ever plays to their own
account. Without Premium, Themi can't control playback, so "play X" sends the item's
link instead. With no Spotify app open, one line says to open it and ask again; nothing
retries in a loop.

MU1 (the Themi Spotify Playback Controls Plan): "stop after this song". Spotify has no
such setting and no song-ended event, so a watch (`music_watches`) waits for it: the
scheduler holds it until 30 s before the song's end (`music.watch`), then a short-lived
task reads the player every 5 s (every second in the last 5) and pauses when the song
changes, seeking the next one back to its start. A skip (the song changes well before its
end) follows the new song; a pause keeps waiting, for 2 hours at most; a seek works the
end out again. Waits use `themi.clock`. Nothing polls Spotify without an active watch; a
watch outlives a restart (`music.rearm` arms it again).

During a body double session, what played is kept on the session row (`music`), as is a
built-in loop they start on the session page, for BD5c's suggestions.

The pages' choice of their music (the session page's "My Spotify", the cook screen's
"Spotify playlists") starts with their liked songs (the default, kept as `LIKED`), then
their playlists. A Shuffle toggle beside it plays the chosen one in order or at random; it's
kept per person (`SpotifyPlayback`) and used by every Play, from the pages or from chat.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, ClassVar

from themi import clock
from themi.accounts import Member
from themi.accounts.preferences import Preferences
from themi.accounts.setting import setting
from themi.autonomy.engine import ExecutionContext
from themi.channels.outbox import Priority
from themi.core.tools import ToolContext, ToolDeclined, ToolFailed, tool
from themi.localtime import to_local, to_utc_iso
from themi_home import keys
from themi_home.connectors.spotify import (
    Device,
    Item,
    LinkRevoked,
    MissingScope,
    NeedsPremium,
    NoDevice,
    Player,
    SpotifyError,
    SpotifyLinks,
)

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi.scheduler import Scheduler

log = logging.getLogger(__name__)

CATEGORY = "music"
PLAY = "music.play"
PAUSE = "music.pause"
NEXT = "music.next"  # F34i: the session page's Next
SHUFFLE = "music.shuffle"  # F47a: the pages' Shuffle toggle
PHONE_NOT_LISTED_TEXT = (
    "Spotify isn't open on your phone right now. Open it there, then tap Play again."
)
NO_DEVICE_TEXT = (
    "Spotify isn't open anywhere I can reach. Open it on your phone or speaker, then ask again."
)
NOT_LINKED_TEXT = "Spotify isn't linked for you yet: it's on the website's Accounts page."
NOTHING_FOUND_TEXT = "I couldn't find {query!r} on Spotify."
FREE_TEXT = "Here it is on Spotify: {link}"
PLAYING_TEXT = "Playing {name} on {device}."
PAUSED_TEXT = "Paused."
LIKED = "spotify:liked"  # their liked songs, shuffled
LIKED_NAME = "Liked songs"
LIKED_LINK = "https://open.spotify.com/collection/tracks"
NO_LIKED_TEXT = "There aren't any liked songs on your Spotify yet."
SHUFFLE_ON_TEXT = "Shuffle on: songs play in a random order."
SHUFFLE_OFF_TEXT = "Shuffle off: songs play in order."
RELINK_TEXT = (
    "To play your liked songs, Spotify needs asking again: on the website's Accounts page, "
    "unlink Spotify and link it again."
)
# Spotify device types someone plays to on purpose: a tap from a phone leaves these playing
CHOSEN_KINDS = {"speaker", "tv", "avr", "stb", "audiodongle", "castaudio", "castvideo",
                "automobile", "gameconsole"}  # fmt: skip
MINE = re.compile(r"\bmy\b", re.IGNORECASE)
# MU1: stop after this song
STOP_AFTER = "music.stop_after"
WATCH_JOB = "music.watch"
MAX_SONGS = 5
WATCH_EARLY = timedelta(seconds=30)  # the job wakes this long before the song's end
FAR_READ = timedelta(seconds=60)  # ... or sooner: a read at least this often (a seek is seen)
NEAR_MS = 45_000  # closer than this, the task watches; further, the scheduler holds it
POLL = 5.0  # seconds between reads near the end
POLL_LAST = 1.0  # ... and in its last LAST_MS
LAST_MS = 5_000
POLL_PAUSED = 30.0
PAUSED_FOR = timedelta(hours=2)  # paused this long: the watch goes, quietly
SKIP_MARGIN = timedelta(seconds=7)  # a song changing earlier than this before its end: a skip
TRIES = 3  # Spotify not answering this many reads in a row: the watch goes, said once
STOP_ONE_TEXT = "OK, I'll stop after {name}, {when}."
STOP_MANY_TEXT = "OK, I'll stop after {songs} more songs, {name} first."
NOTHING_PLAYING_TEXT = "Nothing's playing on Spotify right now."
STOP_FREE_TEXT = "Stopping after a song needs Spotify Premium."
CANCELLED_TEXT = "OK, I'll leave it playing."
NO_WATCH_TEXT = "There's no stop waiting, so the music plays on."
STOP_FAILED_TEXT = "Spotify stopped answering, so I couldn't stop the music after {name}."
STOP_UNLINKED_TEXT = "Spotify isn't linked any more, so I couldn't stop the music after {name}."


class Music:
    def __init__(
        self, services: Services, links: SpotifyLinks, jobs: Scheduler | None = None
    ) -> None:
        self.services = services
        self.links = links
        self.jobs = jobs
        self.db = services.store.db
        self.rng = random.Random()  # a shuffled start, and liked songs' order
        self._watching: dict[int, asyncio.Task[None]] = {}  # MU1: watches being read now

    def install(self) -> None:
        s = self.services
        s.provide(keys.music, self)
        s.autonomy.executors.register(PLAY)(self._execute_play)
        s.autonomy.executors.register(PAUSE)(self._execute_pause)
        s.autonomy.executors.register(NEXT)(self._execute_next)
        s.autonomy.executors.register(SHUFFLE)(self._execute_shuffle)
        s.autonomy.executors.register(STOP_AFTER)(self._execute_stop_after)
        for t in (play_music, pause_music, stop_music_after, cancel_music_watch):
            s.tools.register(t)
        if self.jobs is not None:
            self.jobs.handler(WATCH_JOB, prompt=True)(self.run_watch_job)

    def premium(self, member: Member) -> bool | None:
        """None when they haven't linked Spotify."""
        link = self.links.link(member)
        return None if link is None else bool(link["premium"])

    async def find(self, member: Member, query: str) -> Item | None:
        found = await self.links.with_token(
            member,
            lambda access: self.links.client.search(access, query, mine=bool(MINE.search(query))),
        )
        return found[0] if found else None

    async def _execute_play(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        member = ctx.member
        query = str(payload.get("query", ""))
        uri = str(payload.get("uri") or "")
        item: Item | None = None
        shuffle = shuffled(self.services.store, member)
        try:
            if uri == LIKED:
                item = Item(LIKED, LIKED_NAME, "liked", LIKED_LINK)
            elif uri:  # BD5c's offer: something that played before
                kind = uri.split(":")[1] if uri.count(":") >= 2 else "playlist"
                link = f"https://open.spotify.com/{kind}/{uri.rsplit(':', 1)[-1]}"
                count = int(payload.get("count") or 0)
                item = Item(uri, str(payload.get("name") or uri), kind, link, count)
            else:
                item = await self.find(member, query)
            if item is None:
                return NOTHING_FOUND_TEXT.format(query=query)
            if not self.premium(member):
                self.note_session(member, item.uri, item.name)
                return FREE_TEXT.format(link=item.link or item.uri)
            tracks: list[str] = []
            if item.kind == "liked":
                rng = self.rng
                tracks = await self.links.with_token(
                    member, lambda access: self.links.client.liked(access, rng, shuffle=shuffle)
                )
                if not tracks:
                    return NO_LIKED_TEXT
            devices = await self.links.with_token(member, self.links.client.devices)
            if not devices:
                return NO_DEVICE_TEXT
            device = pick_device(devices, from_phone=bool(payload.get("from_phone")))
            if device is None:
                return PHONE_NOT_LISTED_TEXT
            chosen = item
            client = self.links.client
            start = self.rng.randrange(item.count) if shuffle and item.count > 1 else None
            await self.links.with_token(
                member,
                lambda access: client.play_tracks(access, tracks, device.id) if tracks
                else client.play(access, chosen, device.id, start=start),
            )  # fmt: skip
            await self._set_shuffle(member, shuffle, device.id)
        except NoDevice:
            return NO_DEVICE_TEXT
        except MissingScope:
            return RELINK_TEXT
        except NeedsPremium:
            self.db.execute(
                "UPDATE spotify_links SET premium = 0 WHERE member_id = ?", (member.id,)
            )
            return FREE_TEXT.format(link=item.link or item.uri) if item else NO_DEVICE_TEXT
        except LinkRevoked:
            return NOT_LINKED_TEXT
        self.note_session(member, item.uri, item.name)
        name = "your liked songs" if item.kind == "liked" else item.name
        return PLAYING_TEXT.format(name=name, device=device.name or "your Spotify")

    async def _set_shuffle(self, member: Member, on: bool, device_id: str) -> None:
        """Spotify's own shuffle, to match the toggle: what plays next keeps to it. A
        refusal here leaves the music playing; it's only the order."""
        try:
            await self.links.with_token(
                member, lambda access: self.links.client.shuffle(access, on, device_id)
            )
        except SpotifyError as exc:
            log.info(
                "Spotify didn't take shuffle for member %s (%s)", member.id, type(exc).__name__
            )

    async def _execute_shuffle(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        """The toggle, while something plays: Spotify's shuffle now (it's already saved for
        the next Play, so nothing playing is fine)."""
        on = bool(payload.get("on"))
        said = SHUFFLE_ON_TEXT if on else SHUFFLE_OFF_TEXT
        with contextlib.suppress(SpotifyError):  # nothing playing: the next Play keeps to it
            await self.links.with_token(
                ctx.member, lambda access: self.links.client.shuffle(access, on)
            )
        return said

    async def _execute_pause(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        try:
            await self.links.with_token(ctx.member, self.links.client.pause)
        except NoDevice:
            return "Nothing's playing on Spotify."
        except NeedsPremium:
            return "Pausing from here needs Spotify Premium."
        except LinkRevoked:
            return NOT_LINKED_TEXT
        return PAUSED_TEXT

    async def playlists(self, member: Member) -> list[Item]:
        """F34i: their own playlists, or [] when Spotify isn't linked or doesn't answer."""
        if self.premium(member) is None:
            return []
        try:
            found = await self.links.with_token(member, self.links.client.playlists)
        except Exception as exc:  # no playlists then: the built-in loops are still there
            log.info("No playlists for member %s (%s)", member.id, type(exc).__name__)
            return []
        return list(found)

    async def _execute_next(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        try:
            await self.links.with_token(ctx.member, self.links.client.next)
        except NoDevice:
            return "Nothing's playing on Spotify."
        except NeedsPremium:
            return "Skipping from here needs Spotify Premium."
        except LinkRevoked:
            return NOT_LINKED_TEXT
        return "Next one."

    # ----- MU1: stop after this song --------------------------------------------------

    async def now_playing(self, member: Member) -> Player | None:
        return await self.links.with_token(member, self.links.client.player)

    async def _execute_stop_after(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        member = ctx.member
        songs = min(max(int(payload.get("songs") or 1), 1), MAX_SONGS)
        try:
            player = await self.now_playing(member)
        except LinkRevoked:
            return NOT_LINKED_TEXT
        except SpotifyError:
            return "Spotify didn't answer just now. Ask me again in a moment."
        if player is None or not player.playing:
            return NOTHING_PLAYING_TEXT
        now = clock.now()
        end = now + timedelta(milliseconds=player.left_ms)
        self.db.execute(
            "UPDATE music_watches SET status = 'replaced', updated_at = ? "
            "WHERE member_id = ? AND status = 'active'",
            (to_utc_iso(now), member.id),
        )
        watch_id = self.db.execute(
            "INSERT INTO music_watches (member_id, track_uri, track_name, songs_left, "
            "expected_end, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (member.id, player.track_uri, player.track_name, songs, to_utc_iso(end),
             to_utc_iso(now), to_utc_iso(now)),
        )  # fmt: skip
        self._arm(int(watch_id), end)
        name = player.track_name or "this song"
        if songs > 1:
            return STOP_MANY_TEXT.format(songs=songs, name=name)
        return STOP_ONE_TEXT.format(name=name, when=self._when(player.left_ms))

    def _when(self, left_ms: int) -> str:
        """'in under a minute', 'about 2 minutes', or a clock time past 10 minutes."""
        minutes = round(left_ms / 60_000)
        if left_ms < 60_000:
            return "in under a minute"
        if minutes <= 10:
            return f"about {minutes} minute{'s' if minutes != 1 else ''}"
        family = self.services.store.get_family()
        at = to_local(clock.now() + timedelta(milliseconds=left_ms),
                      family.timezone if family else "UTC")  # fmt: skip
        return f"at about {at.hour % 12 or 12}:{at.minute:02d}"

    def _arm(self, watch_id: int, end: datetime) -> None:
        """Far from the end the scheduler holds the watch; near it, a task reads the player."""
        now = clock.now()
        if end - now > timedelta(milliseconds=NEAR_MS) and self.jobs is not None:
            self.jobs.enqueue(WATCH_JOB, {"watch": watch_id},
                              run_after=min(end - WATCH_EARLY, now + FAR_READ))  # fmt: skip
            return
        self._start(watch_id)

    def _start(self, watch_id: int) -> None:
        running = self._watching.get(watch_id)
        if running is not None and not running.done():
            return
        task = asyncio.create_task(self._watch(watch_id), name=f"music-watch-{watch_id}")
        self._watching[watch_id] = task
        task.add_done_callback(lambda _: self._watching.pop(watch_id, None))

    async def run_watch_job(self, payload: dict[str, Any]) -> None:
        """`music.watch`: near the end now; the task takes over and the job returns."""
        row = self._watch_row(int(payload.get("watch") or 0))
        if row is not None and row["status"] == "active":
            self._start(int(row["id"]))

    async def rearm(self) -> None:
        """`music.rearm`: an active watch with nothing reading it and no job waiting (after
        a restart) is armed again. Only the table is read: no watch, no Spotify call."""
        if self.jobs is None:
            return
        waiting = {
            str(row["payload"])
            for row in self.db.query(
                "SELECT payload FROM job_queue WHERE kind = ? AND status IN ('queued', 'running')",
                (WATCH_JOB,),
            )
        }
        for row in self.db.query("SELECT id FROM music_watches WHERE status = 'active'"):
            watch_id = int(row["id"])
            payload = {"watch": watch_id}
            if watch_id not in self._watching and json.dumps(payload) not in waiting:
                self.jobs.enqueue(WATCH_JOB, payload)

    def _watch_row(self, watch_id: int) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM music_watches WHERE id = ?", (watch_id,))

    def _update(self, watch_id: int, **values: object) -> None:
        values["updated_at"] = to_utc_iso(clock.now())
        sets = ", ".join(f"{k} = ?" for k in values)
        self.db.execute(f"UPDATE music_watches SET {sets} WHERE id = ?",
                        (*values.values(), watch_id))  # fmt: skip

    async def _watch(self, watch_id: int) -> None:
        tries = 0
        while True:
            row = self._watch_row(watch_id)
            if row is None or row["status"] != "active":
                return
            member = self.services.store.get_member(int(row["member_id"]))
            try:
                player = await self.now_playing(member)
            except LinkRevoked:
                await self._give_up(row, member, STOP_UNLINKED_TEXT)
                return
            except SpotifyError as exc:
                tries += 1
                log.info("Spotify didn't answer a watch (%s), %d", type(exc).__name__, tries)
                if tries >= TRIES:
                    await self._give_up(row, member, STOP_FAILED_TEXT)
                    return
                await clock.sleep(POLL)
                continue
            tries = 0
            now = clock.now()
            if player is not None and player.track_uri != row["track_uri"]:
                songs_left = int(row["songs_left"])
                if now >= datetime.fromisoformat(row["expected_end"]) - SKIP_MARGIN:
                    songs_left -= 1  # it ended; a skip just follows the new song
                if songs_left <= 0:
                    await self._finish(row, member)
                    return
                self._update(watch_id, track_uri=player.track_uri,
                             track_name=player.track_name, songs_left=songs_left)  # fmt: skip
            if player is None or not player.playing:
                since = row["paused_since"] or to_utc_iso(now)
                if now - datetime.fromisoformat(since) >= PAUSED_FOR:
                    self._update(watch_id, status="dropped")  # quietly
                    return
                values: dict[str, object] = {"paused_since": since}
                if player is not None:
                    values["expected_end"] = to_utc_iso(
                        now + timedelta(milliseconds=player.left_ms)
                    )
                self._update(watch_id, **values)
                await clock.sleep(POLL_PAUSED)
                continue
            end = now + timedelta(milliseconds=player.left_ms)
            self._update(watch_id, expected_end=to_utc_iso(end), paused_since=None)
            if player.left_ms > NEAR_MS and self.jobs is not None:
                self._arm(watch_id, end)  # sought back, or a long next song: the job again
                return
            await clock.sleep(POLL_LAST if player.left_ms <= LAST_MS else POLL)

    async def _finish(self, row: dict[str, Any], member: Member) -> None:
        """The last song is over: pause, and the next one back to its start. Nothing said."""
        client = self.links.client
        try:
            await self.links.with_token(member, client.pause)
            await self.links.with_token(member, lambda access: client.seek(access, 0))
        except SpotifyError as exc:
            log.info("A watch couldn't pause Spotify (%s)", type(exc).__name__)
            if isinstance(exc, NoDevice):  # it stopped by itself: done all the same
                self._update(int(row["id"]), status="done")
                return
            await self._give_up(row, member, STOP_FAILED_TEXT)
            return
        self._update(int(row["id"]), status="done")

    async def _give_up(self, row: dict[str, Any], member: Member, text: str) -> None:
        """Said, then dropped: a watch that reads `dropped` has had its message sent."""
        try:
            await self.services.outbox.send(
                member, text.format(name=row["track_name"] or "the song"), priority=Priority.REPLY
            )
        finally:
            self._update(int(row["id"]), status="dropped")

    def cancel_watch(self, member: Member) -> bool:
        return bool(self.db.update(
            "UPDATE music_watches SET status = 'cancelled', updated_at = ? "
            "WHERE member_id = ? AND status = 'active'",
            (to_utc_iso(clock.now()), member.id),
        ))  # fmt: skip

    def note_session(self, member: Member, music: str, name: str) -> None:
        """What's playing, on the body double session going on (BD5c learns from it)."""
        if self.services.maybe(keys.body_double) is not None:
            self.services.get(keys.body_double).note_music(member, music, name)


def pick_device(devices: list[Device], *, from_phone: bool = False) -> Device | None:
    """Where to play: the active device, else the first. From a phone (bug 2026-11-18), a
    speaker, TV or the like already playing; else the phone itself (when Spotify lists
    exactly one); never a computer that was last used. None: Spotify isn't open on the
    phone (iOS drops it from the list soon after it stops playing)."""
    active = next((d for d in devices if d.active), None)
    if not from_phone:
        return active or devices[0]
    if active is not None and active.kind.lower() in {*CHOSEN_KINDS, "smartphone"}:
        return active
    phones = [d for d in devices if d.kind.lower() == "smartphone"]
    return phones[0] if len(phones) == 1 else None


class SpotifyPlayback(Preferences):
    """F47a: how their Spotify plays from Themi."""

    module: ClassVar[str] = "spotify"
    spotify_shuffle: bool = setting(False, "Play my playlist in a random order")

    def said(self) -> str:
        return "In a random order" if self.spotify_shuffle else "In the playlist's order"


def shuffled(store: Any, member: Member) -> bool:
    return store.preferences(member.id, SpotifyPlayback).spotify_shuffle


def set_shuffle(store: Any, member: Member, on: bool) -> None:
    store.save_preferences(member, member.id, SpotifyPlayback, spotify_shuffle=on)


def choices(playlists: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The pages' choice of their music: liked songs first (the default), then their
    playlists. [] stays [] (no Spotify)."""
    if not playlists:
        return []
    return [{"uri": LIKED, "name": LIKED_NAME, "link": LIKED_LINK}, *playlists]


def _music(ctx: ToolContext) -> Music:
    music = ctx.services.maybe(keys.music)
    if music is None:
        raise ToolFailed(
            "Spotify isn't set up on this server (SPOTIFY_CLIENT_ID). The session page's "
            "built-in sounds work without it: choose_session_sound."
        )
    return music


@tool(
    "play_music",
    "Play something on their own Spotify when they ask ('play my focus playlist', 'put on "
    "some lofi while I work', 'play Abbey Road'), in a session or not. query: what they "
    "named, in their words. The built-in sounds of the session page (rain, brown noise) "
    "are choose_session_sound.",
    {"query": {"type": "string"}},
)
async def play_music(ctx: ToolContext, args: dict[str, Any]) -> str:
    music = _music(ctx)
    query = " ".join(str(args.get("query", "")).split())[:200]
    if not query:
        raise ToolFailed("Say what to play.")
    if music.premium(ctx.member) is None:
        raise ToolDeclined(NOT_LINKED_TEXT)
    outcome = await ctx.services.autonomy.stage(
        CATEGORY, ctx.member, f"Play {query} on Spotify", {"query": query}, PLAY,
        interactive=True, requested=True,
    )  # fmt: skip
    ctx.replies.append(outcome.message)
    ctx.asked.append(outcome.message)  # done as they asked, and said: the turn ends (P2b)
    return outcome.message


@tool(
    "pause_music",
    "Pause their Spotify when they ask ('pause the music', 'stop the music').",
    {},
)
async def pause_music(ctx: ToolContext, args: dict[str, Any]) -> str:
    music = _music(ctx)
    if music.premium(ctx.member) is None:
        raise ToolDeclined(NOT_LINKED_TEXT)
    outcome = await ctx.services.autonomy.stage(
        CATEGORY, ctx.member, "Pause Spotify", {}, PAUSE, interactive=True, requested=True
    )
    ctx.replies.append(outcome.message)
    ctx.asked.append(outcome.message)  # done as they asked, and said: the turn ends (P2b)
    return outcome.message


@tool(
    "stop_music_after",
    "Pause their Spotify once the song playing now ends ('stop after this song'), or after "
    "more songs ('stop after the next two songs': songs 2). songs: how many to let finish, "
    "this one counted (1 to 5; 1 for just this song). Not for pausing now: pause_music.",
    {"songs": {"type": "integer"}},
)
async def stop_music_after(ctx: ToolContext, args: dict[str, Any]) -> str:
    music = _music(ctx)
    premium = music.premium(ctx.member)
    if premium is None:
        raise ToolDeclined(NOT_LINKED_TEXT)
    said = STOP_FREE_TEXT
    if premium:
        try:
            player = await music.now_playing(ctx.member)
        except LinkRevoked as exc:
            raise ToolDeclined(NOT_LINKED_TEXT) from exc
        except SpotifyError as exc:
            raise ToolFailed("Spotify didn't answer; say so and offer to try again.") from exc
        if player is None or not player.playing:
            said = NOTHING_PLAYING_TEXT
        else:
            songs = min(max(int(args.get("songs") or 1), 1), MAX_SONGS)
            outcome = await ctx.services.autonomy.stage(
                CATEGORY, ctx.member, f"Stop Spotify after {player.track_name or 'this song'}",
                {"songs": songs}, STOP_AFTER, interactive=True, requested=True,
            )  # fmt: skip
            said = outcome.message
    ctx.replies.append(said)
    ctx.asked.append(said)  # done as they asked, and said: the turn ends (P2b)
    return said


@tool(
    "cancel_music_watch",
    "Call off a 'stop after this song' when they change their mind ('never mind, keep playing').",
    {},
)
async def cancel_music_watch(ctx: ToolContext, args: dict[str, Any]) -> str:
    said = CANCELLED_TEXT if _music(ctx).cancel_watch(ctx.member) else NO_WATCH_TEXT
    ctx.replies.append(said)
    ctx.asked.append(said)
    return said


def install(services: Services, links: SpotifyLinks | None) -> None:
    if links is not None:
        Music(services, links).install()


__all__ = ["Music", "SpotifyError", "install"]
