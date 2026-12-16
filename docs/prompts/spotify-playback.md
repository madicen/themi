# Spotify playback: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| MU1 | Spotify: stop after this song | Spotify playback | [x] 2026-12-06 |

### MU1 · Spotify: stop after this song
Status: [x] 2026-12-06
Depends on: BD5b, F47a
Read first: the plan's "What the family sees", "What Spotify allows" and "The track-end
watcher"; `themi_home/music.py`; `themi_home/connectors/spotify.py`; `themi/scheduler.py`
(`enqueue`, `handler`); `themi/clock.py` (`sleep`); `themi/runtime.py` (start-up).
- `SpotifyClient.player(access)` (`GET /me/player`: track uri and name, `progress_ms`,
  `duration_ms`, `is_playing`, device; None on 204) and `seek(access, position_ms)`.
- Migration: `music_watches` (member, track uri, track name, songs left, action `stop`|`move`,
  device name, expected end, status, created/updated). One active watch per member; a new ask
  replaces it.
- `stop_music_after(songs=1)` tool (1 to 5): reads the player; nothing playing → says so and
  stores nothing; otherwise stages `music.stop_after`, whose executor stores the watch and
  enqueues `music.watch` 30 s before the expected end, and answers with the song's name and
  roughly when (minutes, or a clock time past 10 minutes).
- The `music.watch` job starts a background watcher task and returns. The watcher reads the
  player every 5 s, then every second under 5 s left; on each song change it counts down
  `songs left`, and at zero pauses and seeks to 0. A seek recomputes the end; a skip follows the
  new song; paused, it checks every 30 s and drops the watch quietly after 2 hours; a revoked
  link or Spotify not answering 3 times drops it with one message.
- `cancel_music_watch()` tool ("never mind, keep playing"). At start, active watches are re-armed
  from the player's state.
Tests: the plan's test list for stop (one song, two songs, seek, skip, long pause, restart,
nothing playing, not linked, free account, a new ask replacing the old, cancel); no pause before
the boundary; one scenario: Erin asks, the song ends, Spotify is paused and nothing is said.
Energy: none. Playback controls asked for in the moment, not a data stream: no input to
`services.energy`, no new outbox kind (the reply threads under the ask).

Notes:
- Approved 2026-12-06: Michael approved the wording.
- Built and green (2026-12-03). **Waiting:** Michael's check of the wording (the MU rule):
  "OK, I'll stop after Cardigan, about 2 minutes." (or "in under a minute", or "at about
  10:09" past 10 minutes); "OK, I'll stop after 2 more songs, Cardigan first."; "Nothing's
  playing on Spotify right now."; "Stopping after a song needs Spotify Premium."; "OK, I'll
  leave it playing."; "There's no stop waiting, so the music plays on."; and the one later
  message, "Spotify stopped answering, so I couldn't stop the music after Cardigan." (or
  "Spotify isn't linked any more, ..."). Mark `[x]` once he's happy with them.
- Deviation: for more than one song the answer gives no time ("at about 4:40" in the plan).
  Only the playing song's length is known (the queue isn't read), so a time would be a guess.
- `SpotifyClient.player` (a `Player`: track uri and name, progress, length, playing, device
  name; None on 204, no device or no track) and `seek`. Migration: the Spotify module's first
  track, `spotify_schema/0001_music_watches.sql` (`SpotifyModule.migrations`).
- The watch: `_execute_stop_after` reads the player again, replaces any active watch
  (`replaced`) and arms it. Far from the end (over `NEAR_MS`, 45 s) the scheduler holds it:
  a `music.watch` job at `min(end - 30 s, now + 60 s)`. Deviation: the plan's job wakes only
  30 s before the end. A read at least once a minute (`FAR_READ`) sees a seek forward, which
  would otherwise look like a skip. It's about the plan's "3 calls while the job waits".
  Near the end, a task (`_watch`) reads every 5 s, every second in the last 5, and goes back
  to the scheduler if a seek leaves more than 45 s.
- Skip or end: a song change counts as the song ending when it comes within 7 s
  (`SKIP_MARGIN`) of the last worked-out end; earlier, it's a skip, and the watch follows the
  new song (the plan's default, still an open question there). A seek forward and its song
  ending between two reads also looks like a skip. With a read at least every minute that's
  rare.
- Paused, or nothing playing: read every 30 s, the end kept up to date, dropped quietly
  (`dropped`) after 2 hours. Spotify not answering 3 reads in a row, or the link revoked:
  `dropped`, with one message at `Priority.REPLY` (the outbox has no reply-threading, so it
  isn't threaded under the ask). A pause that finds nothing playing (404) counts as done.
- Restart: `music.rearm` runs every minute and reads only the table. An active watch with no
  task reading it and no `music.watch` job queued or running (matched by payload) gets a job
  now.
- Tools: `stop_music_after(songs)` (`songs` is required, as every tool argument is here; 1
  for this song) and `cancel_music_watch()`, in the music group with three new examples and
  "keep playing" in its words. Not linked: declined; free: said, nothing stored; nothing
  playing (or paused): said, nothing staged.
- Fake Spotify: a player that moves with the frozen clock (`play_songs`, `seek_to`, `skip`,
  `pause_here`, `resume`, `down`, and `pauses` and `seeks` recorded), plus
  `GET /me/player`, `PUT /me/player/seek` and `POST /me/player/next`.
- Tests: `tests/scenarios/test_music_stop_after.py` (15: one song, two songs, seek, skip,
  long pause, paused then played, restart, Spotify down, nothing playing, paused, not linked,
  free, replaced, never mind, a clock time). Time moves a second at a time, the scheduler
  ticking every 15 s.
