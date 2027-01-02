# Stories: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| SY1 | Stories: the module, the built-in stories and the Stories page | Stories | [x] 2027-01-01 |
| SY2 | Stories: the button and the story on the wall | Stories | [x] 2027-01-01 |
| SY3 | Stories: reading aloud, and the built-in ones recorded | Stories | [x] 2027-01-01 |
| SY4 | Stories: a voice for the family's own stories | Stories | [x] 2027-01-01 |
| SY5 | Stories: a grown-up's own voice | Stories | [x] 2027-01-01 |
| SY6 | Stories: on any day | Stories | [x] 2027-01-01 |

What Michael asked (2027-01-01): the mocks of Christmas and New Year's mornings had an "A calm story" button that was
never built. He asked for it, with the wall reading the story aloud. Design source: the
[Themi Stories on the Wall Plan](https://claude.ai/artifact/U9xutYro3bkn5Phwjgy9W7). Read it with the Claude Docs
tools, like the other plans. Michael answered its questions on 2027-01-01: Kokoro's voice, the built-in stories on the
wall as soon as the module is on, and the everyday button built and off to start. He also asked that it work on the
other devices that open the wall or Themi, phones and computers. The prefix is SY.

Calm stories (KL8) were in the Little module, so a home with no child in that stage had none (`which_child` refuses). Stories are
a module of their own, which takes them over.

Rules every SY prompt keeps (the plan's "Rules every story prompt keeps"), with the Children track's own rules:

- It works wherever Themi is opened: the frame, the wall on a phone or a computer, and the website. One story screen
  and one player for all of them, which need nothing that only the wall's page has.
- Only when tapped: the wall never starts a story, offers one aloud or calls a child over.
- Only stories a grown-up put on the wall are there. A hard moment's is off it until a guardian says.
- One story, then quiet: nothing plays next by itself, and no moving pictures, games or video.
- Nothing is counted or kept about which story was heard, when or by whom, in the logs either.
- Never leverage: never earned, never tied to bedtime, behaviour or chores. No "good girl" or "good boy", no moral.
- No story Themi writes or brings says that Santa is real, or that he isn't.
- No story's words or sound go to a speech service. Writing one still goes through the router.

### SY1 · Stories: the module, the built-in stories and the Stories page
Status: [x] 2027-01-01
Depends on: KL8
Read first: the plan's "What it is", "The stories" and "Settings, privacy and energy"; KL8's Notes; `little_stories.py`,
`web/little_pages.py`, `new_year.py` (a module); `themi.migration.ownership`.
- `themi_home/stories.py`: `StoriesModule` (`stories`, in the Children group, needing no child and no stage), with its
  summary, sample, aliases, cost, icon, setup guide and a `MenuEntry`. Not in the family template, like Santa.
- Six built-in stories of about 150 words, written for Themi, as files in the package, already split into sentences: small animals, weather
  and quiet mornings. No holiday, no child's name, nothing frightening left open. Each has a short title and a still drawing.
- The module's own table for kept ones: title, kind (gentle or hard moment), the child for a hard moment, the
  words, who kept it, whether it's on the wall. A built-in one taken off the wall is remembered.
- The tool `calm_story` becomes `story`: write (gentle or a hard moment), keep, and put it on or off the wall. Any
  adult asks for a gentle one; a hard moment needs a child's guardian, at any stage. The router gets what KL8's gets;
  for a gentle one only what it's about. The system prompt keeps the rules above.
- The Stories page (`/stories`): every story, read in full, with its wall switch and Delete. A hard moment's switch
  says the whole household will see it, and only her guardians see that story until then.
- The Little module's calm stories move across, once, off the wall, whichever of the two modules is turned on first, through
  each module's own methods. `/children/stories` leads to `/stories`. With Stories off, Little says where they went.
**Energy:** none. No new stream or kind.
Tests: no children, a baby, a school-age child; who may ask, keep, see and switch; the router's call holds only what it
should; words in the request that read as instructions; the move, twice, and with either module off; each built-in
story against the rules (length, sentences, words it mustn't have). Evals: a gentle story, a hard moment, "keep it
and put it on the wall". A scenario.
Notes:
- **Little brings it.** The prompt said "not in the family template, like Santa". Calm stories were Little's, so a home with
  Little on gets Stories with it (`split_from`), and can turn it off by itself. Any other home adds it in Modules.
  `on_clients` (the tests, `make dev`) now applies `split_from` as a real start does.
- The built-in stories are in `story_book.py`, which also splits any story into sentences and screens. The drawings are SY2's.
- `little_stories.py` keeps only what hands the old ones over, once, through `CalmStories.hand_over()`.
  `/children/stories` leads to `/stories`. With Stories off it's a 404, and Little's guide says they're in Stories.
- A hard moment in a home with no child of theirs ("for my nephew") is about a small animal, with no name sent.

### SY2 · Stories: the button and the story on the wall
Status: [x] 2027-01-01
Depends on: SY1, SN4, NY6
Read first: the plan's "On the wall"; SN4's and NY6's Notes; `_santa_morning.html`, `_new_year_morning.html`,
`WallDesk.sheet`, the wall motion track's rules; `tests/unit/test_wall_look.py`.
- "A story" on both morning views, only when a story is on the wall. They ask the module by its key
  (`services.maybe`): the mornings are as they were without it.
- Choosing: up to four, the newest first and then built-in ones, each a large picture and a title. One story opens straight away.
- The story: one or two sentences at a time in large type under its still drawing. A tap on the words goes on. Back a
  sentence, and Close, at least 64px. "The end.", then the screen it was opened from.
- A kept story without a drawing gets a plain one, chosen by its row, never by a model.
- "Open" on the Stories page shows any story its reader may see in the same story screen, on a page of its own
  (`/stories/{id}/read`), on the wall or not. Space, the arrows and Escape work with a keyboard.
- Untouched for ten minutes, it closes. A wall alert covers it, and it's where it was after.
**Energy:** none. No new stream or kind.
Tests: none, one, four and six on the wall; a hard moment's only once it's switched on; one taken off while it's
open; an alert over it; two frames apart; a portrait frame, a landscape one, a phone and a computer, on the wall and
on the website; the keys; a hard moment's story opened by someone who isn't her guardian; light and dark; 4.5:1;
reduced motion; the module off (both mornings' golden pages unchanged). A scenario: the morning, a tap, the end.
Notes:
- `_story_view.html` and `stories.js` are the whole story screen, used by the wall (`#wall-view`) and the Stories page
  (`[data-story-place]`), so a phone and a computer get what a frame does. Its text goes by the screen (`vmin`), not by either
  site's `rem`. `/stories/{key}/read` is a fragment for htmx (a tap on Open also unlocks sound, SY3) or a whole page.
- There's a Go on button too, beside a tap on the words, for a mouse or a screen reader.
- `#wall-view` goes under the wall's alerts while a story is up. `data-keeps-awake` (wall.js) keeps the night screen from
  taking back something nobody is touching.
- The mornings pass `?quiet=1` on before the grown-ups' time; SY3 reads it. Nothing uses it yet.
- A kept story's plain picture is hills, sea or tree, by its number (`_story_art.html`).
- `LOOK_OUT=/tmp/look pytest tests/integration/test_stories_screen.py` saves every story in every shape.

### SY3 · Stories: reading aloud, and the built-in ones recorded
Status: [x] 2027-01-01
Depends on: SY2
Read first: the plan's "Reading aloud" and "To check while building"; `themiWallSound` and `unlock` in `wall.js`; NY3's Notes; `tools/make_pops.py`;
`static/audio/LICENCES.md`.
- First, the licence: what sherpa-onnx's packages, the Kokoro voice and espeak-ng (GPL) ask of someone who shares
  Themi, or a recording made with them. Written in Notes with links. If it stops the plan, stop here and ask.
- `tools/make_story_audio.py`, run by a developer, never in the tests: a clip per sentence. One built-in story in
  three voices for Michael to choose by ear on the frame; until he does, the first Kokoro one is used. Then all six.
- The player: through audio unlocked by the tap that opened the story (on the wall and on the website), one clip after another with a short rest between. The sentence
  being read is marked and the page turns with it. Pause, and Back reads the one before again.
- "Read stories aloud": Quiet (to start), Normal, Off. Before the grown-ups' time on a holiday morning it's Quiet or Off.
- Sound stops at once on Close, on an alert, and when the page is hidden; after an alert, a tap carries on.
- A clip that won't load or play: the words stay, and a tap goes on, as in SY2.
**Energy:** none. No new stream or kind.
Tests: the player in the browser with short silent clips: in order, paused, back, closed part way, a late clip after
Close (nothing plays), an alert, no sound unlocked, a missing clip; how loud, either side of the grown-ups' time;
every sentence of every built-in story has its clip.
Setup: Michael picks the voice, and listens at Quiet from across the room on the Cozyla frame, and once on a phone.
Notes:
- **The licences.** sherpa-onnx is Apache 2.0, and from 2.0.0 no longer has espeak-ng (GPL) in it (its changelog, #4055).
  Kokoro-82M is Apache 2.0 (https://huggingface.co/hexgrad/Kokoro-82M). Nothing stops Themi being shared, with the engine or
  the recordings. `static/audio/LICENCES.md` says where the clips come from.
- **The engine drops a word it doesn't know, without saying so**, as espeak-ng used to fill those in: "carrying",
  "boy's", a nickname. `story_sounds.py` works out ordinary endings from the word they're on, and names what's still
  missing, so a story is never read with a hole in it. SY4 asks a grown-up about those.
- The voice is `af_bella`, at 0.8 speed, with 0.7 s between sentences and 1.2 s between pages: chosen by ear
  (2027-01-01; it was `af_heart` at 0.9). `tools/make_story_audio.py --try DIR fox` makes one in three voices. Another
  choice means changing `VOICE` in `story_speaker.py` and running the tool again (about 10 minutes, 3.1 MB for all six).
- A page opened straight at a story's address hasn't been tapped, so it waits: its button says "Read aloud".
- `?quiet=1` holds "Normally" down to "Quietly" before the grown-ups' time. "Off" is the wall's; a phone or a computer
  still reads aloud, as loud as it's set.
- **For Michael:** choose the voice, and listen at "Quietly" (0.3 of full) from across the room on the frame, and on a phone.

### SY4 · Stories: a voice for the family's own stories
Status: [x] 2027-01-01
Depends on: SY3
Read first: the plan's "Reading aloud"; SY3's Notes on the licence; how `themi.calendars.ics` runs in a process of its own; `roborock` in
`pyproject.toml` and the Dockerfile (an optional extra, "Not in this install").
- `sherpa-onnx` as an optional extra (Apache 2.0, arm64 wheels; about 20 MB). Agree the dependency with Michael, and write it under
  "Fixed technical choices".
- "Voice for your own stories", off to start. Turning it on downloads the voice (about 330 MB) once, from one pinned address,
  checked by its SHA-256 and resumed after a break; it says how large it is first. Turning it off deletes it.
- A story put on the wall is prepared then: one at a time, in its own process, two threads, low priority, limits on
  memory and time, and killed with Themi. Left part way, it carries on by sentence after a restart.
- Clips are files in the data folder, left out of backups and the account bundle, made again when missing or when the
  words or the voice change, and deleted with the story, or when it comes off the wall.
- The Stories page: "Getting its voice ready", "Reads aloud", or why not, in plain words. Until it's ready the wall shows the words.
**Energy:** none. No new stream or kind.
Tests (a fake engine; no download and no real voice in any test): turned on, off, and on again; a broken download, a wrong
fingerprint, no disk space; a process that hangs, dies or runs out of memory; a restart part way; a story changed or
deleted while it's being made; the extra not installed.
Setup: on the Pi, Michael turns it on; write in Notes how long a 150-word story took and what the memory reached. If it's over ten
minutes or slows the wall, use the Piper voice.
Notes:
- The engine was agreed in the plan's decisions (Kokoro, 2027-01-01) and is under "Fixed technical choices".
- The voice is 149 MB, not 330: the int8 v1.0 model (`FILES` in `story_voice.py`, one pinned commit, each file by its SHA-256).
- `story_voice.py` decides what to do and keeps the files; `story_speaker.py` is the process that speaks (two threads, niced,
  1.5 GB at most, and it stops at the next sentence if Themi has gone). The work runs in a task of its own, not in the
  minute's job, which only starts it: jobs run one after another, and a story takes minutes.
- **A word the voice doesn't know isn't left out.** The story stays silent and the Stories page asks "wren sounds like",
  kept for every story (`stories_said_like`). Most nicknames need it once.
- Only a story on the wall gets a voice, as the plan says: one kept off it is read by people, on a phone too.
- On this laptop, two threads: about twice as long as the story lasts, and about 440 MB. **Not yet tried on the Pi**
  (published Pi 4 figures: three to four times as long, so about five minutes a story).
- **For Michael:** on the Pi, turn on "A voice for your own stories", keep a story on the wall, and say how long it took and
  whether the wall slowed. Over ten minutes: use the Piper voice, as the prompt says.

### SY5 · Stories: a grown-up's own voice
Status: [x] 2027-01-01
Depends on: SY3
Read first: the plan's "Reading aloud", its last paragraph on a grown-up's own voice; how the website's and the wall's mic record a clip; KG4's Notes (photos kept encrypted).
- On the Stories page, "Record it yourself": a sentence at a time on a phone, large enough to read from. Listen, do
  one again, and Use this. A story part recorded isn't used.
- The wall plays it in place of Themi's voice; "Use Themi's voice" puts that back and keeps the recording.
- Recordings are encrypted in the module's own table, in backups, and never sent to a model or used to copy a voice. Only
  the person who made one can record over it; they, or a guardian for a hard moment's story, can delete it.
- A change to the story's words drops the recordings of the sentences that changed, and says so first.
- What the frame can play is checked: a phone's format may need changing. No new dependency without asking.
**Energy:** none. No new stream or kind.
Tests: a whole one, a part, one sentence again; who may record, play and delete; a file that isn't sound, and one too
long or too large; encrypted at rest; a member who leaves.
Setup: Michael records one story on a phone and plays it on the frame.
Notes:
- **No new dependency for a phone's format.** The phone's own browser decodes what it recorded and sends plain 16-bit sound
  (24 kHz, one channel), with the quiet ends cut and its loudness evened out. The server takes only that, and writes the
  file again itself. About 3.5 MB a story, encrypted, in the database and so in backups.
- Any story can be recorded, Themi's own too. One recording a story. Nobody else can start one until it's deleted.
- There's no changing a kept story's words yet, so the "says so first" isn't there. A sentence whose words changed (a later
  Themi's built-in story) isn't played, and the whole recording waits until it's read again.
- It stays with this Themi: it isn't in the account bundle, and goes when whoever made it leaves.
- **For Michael:** record one story on a phone (over https, or the browser gives no microphone) and play it on the frame.

### SY6 · Stories: on any day
Status: [x] 2027-01-01
Depends on: SY3
Read first: the plan's "On the wall", its last point, and "Settings, privacy and energy"; the Little Plan's "No screen time on the wall"; the
wall's own rules (the WL track).
- "Stories on any day" (off to start), and "Between" (07:00 and 19:00): a small Stories button on the wall, which opens
  the same choosing. Not at night, while the family's away, or during body double or cooking.
- "Read me a story" at the wall's mic opens the choosing and reads nothing by itself. Matched plainly, with no model.
- In chat, a grown-up's "put a story on the wall" lists what's there and what could be; it never starts one.
**Energy:** none. No new stream or kind.
Tests: each edge of the times, and a time past midnight; the setting off (the golden wall unchanged); night, away and
body double; the mic's words, and near misses ("tell me the story of the vacuum"); no story on the wall. A scenario.
Notes:
- The mic is a School age child's, the only child who talks at the wall. Asking follows the button: with the setting off, or
  out of its times, Themi says "There are no stories on the wall just now."
- "Read me a story about a fox" opens the choosing too. "Tell me the story of the vacuum" doesn't.
- Asked for aloud, one story alone isn't opened at once as it is from a button: what's read is always a tap.
- Both times the same is all day. The wall's own night still hides the button, so a wall that wakes at 8 has none at 7.
- "Away" is nobody at home. Cooking or a body double is anyone's in the household.
- In chat, "put a story on the wall" with none named lists them (`story`'s put_on_wall, with no title).
- After the release (2027-01-01, Michael: it took a row of its own, in its own colours): the button is one of the wall's
  own at the top (`WallPart.button`, for any module). The wall's settings choose Talk to Themi, Body double, and icons only.
  A button's words never wrap: with no room for them all, `wall-fit.js` leaves the icons.
