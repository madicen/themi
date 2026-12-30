# App: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| AP2 | App: made for the wall | App | [x] |
| AP3 | App: installing and updating from Themi | App | [x] |
| AP4 | Visits: the sign-in | App | [x] |
| AP5 | Visits: on the wall | App | [x] |
| AP6 | Visits: the cook screen on the frame | App | [x] |
| AP7 | App: dimmer at night | App | [x] |
| AP8a | The website as an app on any phone | App | [x] |
| AP8b | The website as an app: notifications | App | [x] |
| AP9 | App: on an Android phone or tablet, for other households | App | [x] |

### AP2 · App: made for the wall
Status: [x] 2026-12-29
Depends on: AP1
Read first: AP1's Notes (what the frame allows); the plan's "The app itself" and "What changes in Themi";
`themi_home/web/static/wall.js` (`shownAs`, `fullButtonShown`, `hold`, the trills), `wall_devices.py` (`DISPLAYS`),
`wall/frames.html`.
In the app:
- Full screen always, bars back for a moment on a swipe. The screen held on, unless AP1 found it fights Cozyla's sleep.
- Sound without a touch (`setMediaPlaybackRequiresUserGesture(false)`).
- The microphone only for Themi's origin, and only audio; Android's own question comes the first time Talk is used.
- Themi can't be reached: the wall's service worker shows its kept screen; with none kept, a native "Can't reach Themi.
  Trying again." that retries, with longer gaps up to a minute, and when the network returns.
- The page's process dies (`onRenderProcessGone`): a new WebView, not a closed app.
- Holding the top-left corner for 3 seconds opens the app's menu: Reload, Change address, Cozyla's home screen. A tap
  there still reaches the page.
- The user agent ends with `ThemiApp/<version>`.
In Themi:
- `DISPLAYS` gains `app` ("The Themi app"). `shownAs()` returns it for that user agent, and the full-screen button is
  hidden. The version is kept on `wall_devices` (a migration of the wall's) and shown on Wall frames.
- `wall.md`: the app first, Chrome as the other way; the kiosk browser advice goes.
Tests: `app` and its version are stored, and an odd or overlong version is stored as nothing; Wall frames' words; the
button's rule in the browser test with that user agent; Chrome's behaviour unchanged. In CI: the retry gaps, the
microphone's rule by origin. On the frame: pull the Wi-Fi, restart Themi, restart the frame.
Energy: none.

Notes: As written. Not tried on the frame (AP1's list).

### AP3 · App: installing and updating from Themi
Status: [x] 2026-12-29
Depends on: AP2
Read first: the plan's "Installing and updating"; `.github/workflows/release.yml`, `Dockerfile`; `themi_home/wall.py`;
Google's current developer verification pages (linked in the plan: the dates may have moved).
- Release builds a signed APK before the image, with the app's version from the release's, and puts it in the image. The
  signing key is a GitHub secret. A release without the key set still builds the image, without the app, and says so.
- `/app` (no sign-in; nothing private on it) says what the app is, the steps, and downloads the file. With no APK in
  the image, or the wall module off, it isn't there.
- Wall frames says "An update is ready" when a frame's app is older than the image's. The app's menu gains Update: it
  downloads from Themi's own origin and hands the file to Android's installer, which refuses another signing key.
- Docs: `DEVELOPMENT.md` (building it, the key and its backup), `wall.md` (installing, updating).
Tests: `/app` with and without the file, its media type and that it's behind no sign-in; the older-than rule (equal,
newer, unknown); the route with the wall off. The release workflow's no-key path.
Energy: none.
Setup: Michael makes the key with the command in the docs, stores it as a secret, and keeps a copy somewhere safe. If
he wants to install without a cable once Google's rules reach the US, he registers the app on a free limited
distribution account. The frame's AP1 build is removed and paired once more, since its key differs.

Notes: `/app`, the signed build in a release and the app's Update are in. The app's version is that of the last release that
changed `android/` (`tools/app_version.sh`), so a frame isn't told to update for nothing. A release without the two
secrets, `THEMI_APP_KEY` and `THEMI_APP_KEY_PASSWORD`, has no app and says so. The release workflow hasn't run with
these changes, and the image wasn't built here. Michael: make the key (docs/DEVELOPMENT.md) and keep a copy.
Added 2026-12-30 at Michael's asking: Connect this device on `/app` opens the installed app with the address filled in
(`themi://connect/…`). A person still presses Connect, and an app that has an address ignores it, since any web page can
send one. Not tried on a frame.
Changed 2026-12-30: v0.15.3 went out with no app, because the key's secret was empty. A release now checks the key first
(`tools/check_app_key.sh`) and stops without a good one, unless the repo's variable `THEMI_NO_APP` is `true`.

### AP4 · Visits: the sign-in
Status: [x] 2026-12-29
Depends on: none
Read first: the plan's "The wall and the website in one app" and "A visit"; `themi/web/auth.py`, `themi/web/kit.py`
(`current`, `admin`, `checked`, `signed_in`); `themi_home/wall_desk.py` (`frame`, `member`, `viewer`) and every caller
of `desk.member`; `passkey_pages.py`; `themi_google/web/google_pages.py` (it reads the session itself).
A visit is a web session of a third kind, in the core: whose it is, where it is ("Wall"), and when it ends.
- `WebAuth.start_visit(member, where, frame_key)`: ends after 3 idle minutes. Reading it never extends it, unlike a
  person's session: only `POST /visit/still` does, sent by the page on a real touch, at most every 20 seconds. No visit
  lasts more than an hour.
- `end_visits(frame_key)`: the wall calls it when a frame is signed out. An ended visit's request gets the same
  answer as a signed-out one, but leads back to where it came from (`/wall`), not `/signed-out`.
- Refused in a visit, with a plain page ("Open this on your own phone"): everything `kit.admin` guards, for admins too;
  linking or removing an account; passkeys and recovery; AI keys; account moves; making a sign-in link. List them in
  one place, and have a test walk the site's routes so a new admin page is refused without anyone remembering it.
- `desk.member` is None whenever the request comes from a paired frame, visit or not: the wall under a visit stays a
  shared screen. `viewer` already asks for the frame first.
- `base.html` draws the strip in a visit: "Michael's Themi" and Done (a POST that ends it). A small script sends
  the touches and goes back to the wall when the time is up. The server's rule is the one that counts.
Tests: idle to the second with a frozen clock; polling `/chat/log` doesn't extend it and a touch does; the hour's limit;
each refused group, by the route walk; the wall's private-event and Talk views on a frame with a visit open show
what a frame sees; another member's and an ordinary session are unchanged; CSRF as elsewhere; Done; the strip isn't
drawn outside a visit.
Energy: none: signing in says nothing about anyone.

Notes: `WebAuth`'s third kind of session, `themi/web/visits.py` (what a visit is refused, in one place, walked over every route
by a test) and `0244_visits.sql`.

### AP5 · Visits: on the wall
Status: [x] 2026-12-29
Depends on: AP4
Read first: the plan's "A visit"; `themi_home/wall_talk.py` and `_view_talk.html` ("Who's this?"); `wall_devices.py`;
`themi/channels/kinds.py`; WL1's Notes; CH3's rule for what Themi says on a shared screen.
- **My Themi** on the wall (its place: beside Talk) asks whose, from the adults who can sign in to the website. A
  child's own account waits for the KT and KN prompts.
- Pressing a name shows a two-digit number and "Check your phone", and sends that person, through the outbox on their own
  surface: "Open your Themi on the Wall? It shows 47. Anyone in the room can see it." with **Open it** and **Not me**.
  It's never sent to the wall itself.
- Open it: the waiting frame's next poll starts the visit (AP4), sets its cookie on that frame only, and opens `/`. The
  message is edited to say it opened; Not me closes the ask on the wall without saying why.
- An ask lasts 2 minutes and works once. One at a time per frame; at most 3 per person in 10 minutes; Not me stops asks
  for that person for 10 minutes. Signing the frame out drops its ask and ends its visits.
- The idle time is a `setting(...)` on `WallSettings`: 2, 3 or 5 minutes, 3 unless changed. So is whether My Themi is
  on the wall at all.
- The asks' table is in the wall's migrations, owned `local` (`themi.migration.ownership`).
Tests: the whole path; the wrong frame can't use another's ask; expired, used twice, Not me, the limits; someone who
can't be reached on a phone gets it in the website's chat, and the wall says so; nothing about the visit is on the
wall for others after it ends. Scenario: Erin opens her Themi on the wall, ticks something, walks away; three minutes
later it's the wall again and her pages are refused.
Energy: neither. A new kind, `wall_visit`: `energy="neither"`, `timing="answer"` (they pressed it), not silent. No push,
no switch.

Notes: As written: `wall_visits.py`, `wall_visit_pages.py`, `0014_wall_visits.sql`, settings `my_themi` and `visit_minutes`. Not
tried on the frame.

### AP6 · Visits: the cook screen on the frame
Status: [x] 2026-12-29
Depends on: AP5
Read first: the plan's "Cooking on the frame"; WL5b's Notes (why the cook screen opens on a phone);
`themi_home/web/wall_list_pages.py` (`dish_cook`), `session_pages.py`, `static/cook.js` (`voice`, wake lock, alerts),
`wall_talk_pages.py` (a recorded clip).
- After Start cooking on the wall, "Open it here" beside "It's on Erin's phone". It asks as AP5 does, for a visit that
  reaches only `/session` and what it loads, and lasts until the cooking ends, 4 hours at most, with no idle limit.
  AP4 gains that kind; anything outside `/session` is refused in it.
- The wall is one tap away and back while cooking, and its kitchen alerts still show. One device beeps for a timer,
  not both pages.
- Voice: where the browser has no speech recognition (the app's WebView, by AP1's findings), the button records a clip
  and has it written out as Talk's is. Where it has it, nothing changes.
Tests: the scope, by walking routes; it ends with the cooking and at 4 hours; the voice button's two ways in the browser
tests; a scenario from the dish to the last step. On the frame: hands-on with a real recipe.
Energy: none new: cooking's own signals go in as they do today.

Notes: A cook visit reaches only `/session`, has no idle limit and ends with the cooking, or after 4 hours. Anyone at the frame
can use it as the cook until then, Ask Themi included; the chat there shows only what was asked on a cook screen. The
cook's own phone page doesn't chime while the frame has the cook screen. Where there's no speech recognition the voice
button records up to 15 seconds and Themi writes it out; the app's WebView always does, since its recognition doesn't
work. `test_push_to_talk` now takes MediaRecorder away too, because with it the button records. Not tried on the frame.

### AP7 · App: dimmer at night
Status: [x] 2026-12-29
Depends on: AP2
Read first: AP1's and AP2's Notes; WL6 and `nightMode` in `wall.js`; AndroidX WebKit's web message listener.
- The wall tells the app "night" or "day", one way, through a message listener open to Themi's origin alone. The app
  lowers its own window's brightness at night, and a touch brings it back for as long as the wall shows its full screen.
- Themi doesn't draw differently. In Chrome, nothing happens.
- A setting on `WallSettings`: how dim, or not at all.
Skip it, and say so here, if Cozyla's own night brightness already does this well.
Tests: the message is sent once per change and never without the app; the brightness rule in CI.
Energy: none.

Notes: The wall says "night 30" or "day" to the app, once a change; an alert brightens it. The setting is on the wall's page (30%
unless changed, or not at all). Whether Cozyla's own dimming already does this isn't known: if it does, turn it off there.

### AP8a · The website as an app on any phone
Status: [x] 2026-12-29
Depends on: none
Read first: the plan's "Prompts" and "Open questions"; the wall's and session page's manifests and `wall-sw.js`;
`themi/web/templates/base.html`.
What the iPhones get, with no app store.
- A manifest and icons for the whole site, and "Add to Home Screen" steps for iPhone and Android.
- A service worker that only says when Themi can't be reached. No page with someone's data is kept on the phone. It
  leaves the wall's own service worker alone.
- Signing in from the Home Screen: an iPhone's Home Screen app may not share Safari's cookies, so check how a sign-in
  link gets someone into it, on a real iPhone, before the rest.
Tests: the manifest and its icons are served; the worker keeps no page; the wall's worker still has the wall.
On Michael's iPhone, written in Notes: adding it, signing in, opening it with Themi off.
Energy: none: it's a way to show pages that exist.

Notes: `/phone` has the steps and makes a sign-in link to copy; the signed-out page takes a pasted one. That's there because an
iPhone's Home Screen app isn't thought to share Safari's sign-in: Apple doesn't document it, and it wasn't checked first
on a real iPhone as asked, so it's built to work either way. To write here from Michael's iPhone: adding it, signing in,
opening it with Themi off.

### AP8b · The website as an app: notifications
Status: [x] 2026-12-29
Depends on: AP8a
Read first: AP8a's Notes; TP13; `themi/channels/{base,channel_set,surfaces,outbox}.py`; `themi/standard/web_chat.py`;
RFC 8291 (web push encryption) and WebKit's current page on web push for Home Screen apps.
Web push as how the website's chat reaches a phone.
- The notification shows the message itself (Michael, 2026-12-29). Someone who wants it private turns Themi's
  notifications off on their phone. Themi has no setting of its own for hiding the text.
- The text is encrypted between Themi and the phone (RFC 8291), so Apple's, Google's or Mozilla's server carries it
  without being able to read it. It does see when a message is sent, roughly how long it is, and to which device. The
  page where it's turned on says so in a sentence.
- Each person turns it on from a button on their own phone (iPhones only allow asking after a press, in a Home Screen
  app). Pressing a notification opens the message in the chat. A message too long for a push is cut short, not dropped.
- With Private on it works the same, for whoever turns it on: this is TP13's third choice, answered yes. The Private page's
  words about reminders change to match.
- It goes with the website's chat: someone on Telegram isn't told twice.
- Quiet hours, daily limits and pauses hold, since the outbox decides. A subscription the push server says is gone is
  removed. The keys are encrypted at rest, and subscriptions are owned `local` (`themi.migration.ownership`).
- Not on a paired frame, and never offered in a visit (AP4): the frame would keep showing that person's messages.
Tests: a fake push server: encrypted, sent once, gone, unreachable; the long message; Private on; refused on a frame and
in a visit; a message held by quiet hours sends nothing. Scenario: a reminder reaches a phone with the page closed.
Energy: one more way for the outbox to deliver; an opened notification isn't a new signal.
Setup: Michael and Erin turn it on, on their own iPhones.

Notes: `themi.standard.web_chat_push`: the encryption (checked against RFC 8291's own example), Themi's key, only the known push
servers, and tries again each minute for up to an hour until the message is seen. Nothing is sent within 2 minutes of
the person writing in the chat. With Private on, push servers are its one exception, by name, and docs/PRIVATE.md says so.
Tried only against a fake push server. Michael and Erin: add Themi to the Home Screen (`/phone`), then Chat >
Notifications there. Someone on Telegram keeps getting Telegram's instead.

### AP9 · App: on an Android phone or tablet, for other households
Status: [x] 2026-12-29
Depends on: AP3, AP8b
Read first: the plan's table of sign-ins and "Installing and updating"; AP3's and AP8b's Notes; Google's current
developer verification pages.
Nobody at home has an Android phone: this is for other households (Michael, 2026-12-29).
The same app, asked at first run what it's on: "A screen on the wall" (as now) or "My own phone or tablet", which
opens the website with a person's sign-in link and has the wall in the menu, as the website does.
- Needs: Back, photos and files for the chat, and links to other sites in the browser. Linking a Google account has to
  happen in the real browser, because Google refuses to sign in inside a WebView, so `/auth/google` needs a way back.
- Settle first, with Michael: notifications. A WebView isn't expected to have web push (check). The choices are AP8b's
  through the phone's browser, a connection the app keeps open itself, or Firebase, which breaks the "no Google
  services" rule and needs a key every household's Themi would share. Compare with just using AP8a and AP8b on Android.
- Settle first, with Michael: who the app is registered to. A limited distribution account stops at 50 devices, so other
  households' phones and frames likely need a full one, with a photo ID and proof of address.
Tests: the choice at first run and what each opens; in CI, links and Back. On a borrowed Android phone or an emulator.
Energy: none.

Notes: Built 2026-12-29, all but the two decisions. The first screen asks what it's on. "My own phone or tablet" opens the website
(a sign-in link can be typed as the address), with the bars showing, Back leaving the app, other sites and email
addresses in their own apps, and files saved where the person says. It calls itself `ThemiPhone`, so Themi doesn't take
it for a frame. Signing in with Google happens in the phone's browser and ends in a button back to the app, with a
sign-in link good once; linking an account ends in the browser too, and the person goes back by hand. Unit tests cover
the choice, links and the way back; nothing tests Back itself, and it hasn't run on a phone or an emulator. To check
there: that pressing "Link" on Accounts opens Google in the browser.
Decided (Michael, 2026-12-29):
- Notifications: the app has none of its own. Other households use the Home Screen version in their phone's browser (AP8a,
  AP8b), which has them; the app says to turn them on there.
- Registration: Google's free limited distribution account, which stops at 50 devices and needs no government ID. Michael
  makes it and registers `io.github.madicen.themi` with the release key (docs/DEVELOPMENT.md). Google's rule already holds
  in Brazil, Indonesia, Singapore and Thailand, and goes worldwide in 2027.
