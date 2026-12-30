# Wall motion: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| WM1 | Wall motion: cards, pages and alerts | Wall motion | [x] 2026-12-29 |
| WM2 | Wall motion: chores, dragging, Undo, days and night | Wall motion | [x] 2026-12-29 |

Michael, 2026-12-29: "Popups and closing things right now jump between states." Every action on
`/wall` gets a short, smooth move. How it looks is in the interactive mock,
[Wall: smooth motion](https://claude.ai/artifact/VQPKvmmtXezRt964th7pDv) (agreed the same day; a design
canvas: read its files with the artifact tools). Its "Smooth" is what to build; its times are the ones
below. It jumps today because each tap swaps a whole part's HTML and `closeView()` empties
`#wall-view` at once, so nothing is left to move.

Rules every WM prompt keeps:

- **Quiet refreshes.** The parts poll every 15 to 60 seconds. A poll that changes nothing moves
  nothing; one that changes something moves only that. Nothing on the wall moves to be noticed.
- **One script,** `home/wall-motion.js`, loaded before `wall.js`, holds every time and curve and the two
  ideas: *enter and leave* (what leaves stays until its move ends, then is removed), and *settle* (note
  where things are before a swap, by their own key, and glide them from there after it, in
  `htmx:beforeSwap` and `htmx:afterSwap`). `wall.js` calls it; it knows no feature.
- **Never in the way.** A tap counts at once, also mid-move: a second one takes over from where things
  are, and what's leaving takes no touches. No request waits for a move.
- **Cheap to draw.** Only moving, scaling and fading (`Element.animate`), never width, height, top or
  blur. Not the browser's View Transitions: they can hold up taps, and would fade whole parts at each
  poll.
- **Instant when it should be:** with `prefers-reduced-motion`, with no `Element.animate`, and when
  the page is hidden. Then the wall does exactly what it does today, in the same order, and it is
  never left half way: a move that is cut short still ends in its end state.
- Every shape has it: portrait, landscape and the phone. The phone's tabs still switch at once.
- `.wall-sheet` is centred by its own `transform`, so a move mustn't overwrite it (the separate `scale`
  and `translate` properties, or a keyframe that keeps it). A `transform` on a parent also moves the
  fixed things inside it (`#wall-view` is inside `.wall-screen`; so is a held task): move the parts,
  never their parent.

### WM1 · Wall motion: cards, pages and alerts
Status: [x] 2026-12-29
Depends on: WL9d, WL12, WA7
Read first: the mock; `static/{wall,wall-shape}.js`, `static/wall.css` (the sheet, the alerts),
`wall/{home,_sheet,_alerts}.html`; Wall alerts' WA2 and WA7 Notes.

- `wall-motion.js` as above, with its enter, leave and settle.
- **A card or a page opens** (280 ms) out of what was tapped, fading in and growing from 0.82, while the
  backdrop fades in (200 ms). With nothing tapped (the phone's People tab, a page opened by itself)
  it only fades in.
- **It closes** (200 ms) back to where it came from, however it's closed: ✕, Back to the wall, the
  backdrop, the 2-minute close, a finished body double. `closeView()` still refreshes the columns
  when something changed, and a card opened while one is leaving takes its place.
- **The same card drawn again** (a tick on a person's page, the 3-second mark, Talk's poll and its
  mic's own fetch, a session's redraw) doesn't open again: it stays put, its scroll kept. A card
  opened from a page, and Back to that page (F104b, MV3), fades across without the backdrop
  blinking.
- **An alert arrives** (400 ms): the wall fades back and it settles in from just above. Only a new
  `data-alert`: a poll, a tick of the countdown and a new state of one already showing don't
  bring it in again. Answered or over, it lifts away (200 ms) and the wall comes back.
- **Tucked** (WA7): the alert folds up (160 ms), then the strip comes in while the wall's parts slide
  down to make room (260 ms); and back. `fit()` still measures the places things end in.
- Sounds, the wake lock and the countdowns don't wait for any of it.
Energy: none.
Tests: Chrome (as `test_wall_alerts_tuck_browser.py`, held still with the animations' own
`currentTime`, never a sleep): a card opens from the event tapped and is centred at the end, in
portrait, landscape and on a phone; it's gone from the page after closing, by each way; a second
tap mid-close opens the new one; a tick on a person's page starts no opening; a poll with nothing
new leaves `document.getAnimations()` as it was; an alert comes in once over two polls; tuck and back end
where they do today; with reduced motion nothing animates and each ends the same. The existing wall
browser tests pass unchanged, or a changed one says why.
Scenario: none of its own: what's on the wall is the same.
Setup: Michael looks at it on the Cozyla frame, whose speed nobody has measured: a card opening and
closing, a person's page, and an alert tucked. Smooth: WM2 goes ahead. Not smooth: say which, and
that one becomes a plain fade, or stays instant.

Notes: What leaves is taken off the page at once, as before, and a copy of it (`.wall-leaving`, no ids,
names or `hx-`, no touches) does the moving, so no other code ever finds something half gone. `wall.js`
works the same without `wall-motion.js`, which is how the older browser tests load it: they're
unchanged. Tucking is the exception: `alerts-tucked` comes after the 160 ms fold. A tucked alert that's over
lifts away before the wall comes up. A card drawn again keeps its scroll now too, as pages did.
`tests/integration/test_wall_motion_browser.py` runs the real page and htmx with every move held.

### WM2 · Wall motion: chores, dragging, Undo, days and night
Status: [x] 2026-12-29
Depends on: WM1
Read first: the mock; WM1's Notes; `static/{wall,wall-flow,wall-fit}.js`,
`wall/{_columns,_smalls,_view_person,_view_together,_view_day,_view_calendar,_night}.html`.

- **A tick** (260 ms): the ring fills, the chore glides to its new place and the rest close up, in the
  columns, Together's strip, a person's page, Together's and the lists. Things are matched by
  `data-key` (the lists' rows have none yet), never by their place in the list. One that folds away ("✓ 3 done") fades out.
- **Changed elsewhere** (chat, another frame, a poll): the new one fades in, a gone one fades out and
  the others make room. What only changed its words doesn't move.
- **Kept as they are:** each column's scroll (F70e), "Who did it?" and "How much?" open through
  refreshes, and what's scrolled out of sight isn't moved.
- **Dragging:** the rows make room smoothly as the gap moves; let go, the chore glides from the finger
  into the gap (260 ms) while still `held`, since a column cuts off what's outside it. The request
  goes at the drop, and its answer doesn't make the chore jump back. Put on Delete, it fades there.
- **The Undo bar** slides up from the foot (260 ms) and away (200 ms), after its 8 seconds or a tap.
- **Day before, day after** and the calendar's swipe: the day slides in from the side it was turned
  to (220 ms); the card stays put.
- **Night:** the wall dims to the night clock (1.2 s). A touch brings it back in 600 ms, the morning
  in 1.2 s (200 ms looked like a cut: Michael, 2026-12-29), and that touch is still only a wake
  (F80b); the baby's buttons and the last call work at once, as now. The night colours change under
  the dark, not in view.
Energy: none.
Tests: Chrome, as WM1's: a ticked chore ends where the server put it, starting from where it was; two
quick ticks both count; a chore added elsewhere moves only itself and those under it; a refresh with
nothing new moves nothing and keeps the scroll; a drop on another column ends there, a refused one
goes back; Undo comes and goes on its time; next and previous come from the right sides; the waking
touch ticks nothing, mid-fade too; reduced motion ends the same with nothing animated. The drag,
wake and scroll browser tests pass unchanged, or a changed one says why.
Scenario: none of its own: what's on the wall is the same.
Setup: Michael looks at a tick, a drag and the night on the frame.

Notes: Michael asked for both prompts in one go (2026-12-29), so this didn't wait for WM1 on the frame: that look
is still to do, for both. What isn't smooth there becomes a plain fade: every time is in `TIMES` in
`wall-motion.js`. The dim to night keeps the day's classes, with `body.dusk`, until it's dark. A
chore dropped on a person's chip fades like Delete. One bar replacing another (Undo's answer) stays put. The day slides
from 2.5rem, inside a card's padding. The wall under an open page isn't moved. The lists' rows have a
`data-key`.
