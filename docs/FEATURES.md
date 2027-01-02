# What Themi does

A tour of Themi by area. Every area is a module (or a few) that can be turned on or off from
the Modules page, so a household runs only what it uses. Each module's page there has a short
sample chat, to see what it's like first. The [README](../README.md) has the
pictures; this page has the detail.

- [How Themi talks](#how-themi-talks)
- [Your day](#your-day)
- [The wall](#the-wall)
- [Children](#children)
- [Trips](#trips)
- [Tasks, chores and routines](#tasks-chores-and-routines)
- [Email](#email)
- [Food: groceries, meals and cooking](#food-groceries-meals-and-cooking)
- [The house](#the-house)
- [Getting things done together](#getting-things-done-together)
- [Trust: what Themi does on its own](#trust-what-themi-does-on-its-own)
- [Privacy and your data](#privacy-and-your-data)
- [Any household](#any-household)
- [Not just for families](#not-just-for-families)

## How Themi talks

- **Talk to it anywhere**: **Telegram**, **Discord**, a chat on the **website**, the **wall** in
  the kitchen, and **Slack** DMs for a work Themi. Each does everything on its own (questions, approvals,
  buttons, pictures, voice), whichever others are on. Themi answers where it was asked and
  remembers one conversation across them. Private cards never show on the wall. Each person
  has their own chat; a family group works in Telegram ("Themi, ...")
  or in a channel of your Discord server (mention Themi).
- **Every message can act.** Each message goes to Themi with its tools, so "we're nearly
  out of coffee" or "at some point we need to spray the roses" is kept (as a grocery item or
  a task), and the reply says plainly what was done and where. A reply that's unsure what
  was meant offers one tap to settle it. Themi can look things up on the web mid-chat.
- **Think it through.** A problem-shaped question gets "Want to think it through?" (or
  start one with `/think`). Themi asks at most two short questions, offers three or four
  options as buttons, helps settle the details, then makes the tasks, lists and events
  you agree to. Each talk ends with a short summary, kept on the website's Talks page and
  found again later ("what did we decide about the pacifiers?").
- **Timed to each person's energy.** Themi learns when someone tends to have room for
  things and holds non-urgent prompts for a good moment. It reads what they tell it, what
  they get done (credited to whoever did it), the load of their calendar, the road and
  work, and things that tend to weigh on a day: a gray stretch, a hot day, early dark, a
  late night or a heavy day before. It learns which kinds of message land at which times,
  and holds a kind back from the part of the day it does worst in. Sick days, breaks and
  burnout are states of their own, and what people say about their energy ("today's a
  lot") tunes the read. It never shows anyone a score; the private "My week" page says what
  it learned, and from what, in words. Each input has its own switch.
- **Never a demand.** Every message passes a check that softens commands and pressure
  ("You need to..." becomes a question with an easy way out). How strict is up to each
  person.
- **A daily budget.** Only a few unasked-for messages a day. Urgent things (a reminder you
  set, a medicine, "time to leave", an urgent email) always come through.
- **When it's too much**: "today's too much" gets a few things now and the rest spread over
  the coming days. **Burnout mode** holds nearly everything, makes no demands, and quietly
  passes what can't slide to a partner: one message a day at most, at most two new things in
  it, and "That's too much" gets ways out instead of a push. Someone's own medicine still
  gets its nudge, and the people they chose for it (nobody, until they do) hear when it isn't
  ticked off. **When I'm running on
  empty** is a page to decide all of that on a good day: what still comes to you, what goes
  to your partner, the short version, and what waits. Routines shrink to that short version,
  and steps others depend on (the lunches) move into the partner's routine until it ends.
  Nothing piles up meanwhile, and coming back takes two weeks: one small thing a day, then two. After
  three weeks Themi says hello, with nothing to answer, and asks the partner how it is. **Breaks** pause Themi and end with a gentle question.
- **When someone sounds unsafe**: plain words of wanting to die or be hurt get a kind,
  direct reply with who to call at any hour (your own country's numbers, checked by whoever
  sets Themi up), and an offer to let the people you chose know you'd like company. Nobody is told
  without a tap, and what was said isn't kept in reports, notes or the journal.
- **Voice notes, photos and PDFs.** A photo of a school flyer becomes an event; a photo of a
  recipe becomes a recipe; a photo of a to-do list becomes tasks; a manual becomes a guide
  the family can ask about.
- **Bug reports from the chat**: `/bug` and `/idea`, or just "that's a bug...".

## Your day

- **One morning message**: a good morning and today's calendar, with buttons for today's
  tasks, held email, everything else and "just one thing". See
  [MORNING_MESSAGE.md](MORNING_MESSAGE.md).
- **The day card**: the same day drawn as a picture, with the weather, your calendar, time
  held for tasks and what's waiting. Pictures of the week, your tasks, the family's chores and
  routines are a message away too.
- **Calendars**: reads each person's Google calendars (privately, unless they share),
  creates and moves events after a yes, spots the same event twice, and blocks time for
  tasks.
- **When to leave**: drive times with live traffic (TomTom, or OpenStreetMap for free) and
  a "start getting ready" heads-up. The leave time covers the whole way in:
  - **A stop on the way.** "We need to get gas on the way" finds stations along the route
    and picks the one that adds the least time, or a preferred brand if it's nearly as
    quick (brands to prefer or avoid are a setting). "What are my options?" lists three;
    "use the Costco instead" or "skip the gas" changes it. The drive is timed through the
    stop.
  - **Parking and the walk in**, per place, guessed from the map (TomTom or
    OpenStreetMap) until someone says. Themi asks once about a new place, in the days
    before the first event there.
  - **Time to settle**, per person: the minutes someone likes to have on arrival.
  - **"I'm leaving now"** in chat is the same as We're off on the wall: no reminder to
    leave, no getting-ready card. "We're leaving" is for everyone going.
  - The heads-up message has the address and a Google Maps link, and "the same place as"
    another event copies its address.
- **Weather**: a line in the morning only when the day's weather is worth knowing (rain,
  snow, a freeze, real heat, strong wind), with US warnings from the National Weather
  Service.
- **The wall**: a page for the family's wall frame (a Cozyla, or any tablet or screen):
  the time, today's events on one track, everyone's routines, chores and to-dos, the week
  ahead with each calendar's colour, and the shared lists. See [The wall](#the-wall).
- **Parcels**: any carrier's tracking number from shipping emails and carriers' alerts,
  checked with UPS and USPS or read from the carrier's own tracking page (plainly, or
  through Tavily within a monthly budget), on the wall and in the morning. A delivered
  parcel raises a doorstep alert on the wall; "Not there" starts Themi's follow-up. A
  DoorDash or Safeway delivery gets a card of its own ("Dinner's here!").

## The wall

A page for a frame in the kitchen, a spare tablet or a phone, signed in once with a
code from the website.

- **It fits the screen.** An upright frame stacks the day, the columns, the week and a
  strip of lists. A landscape screen puts the week and the lists down a rail. A phone has
  Today, Lists and People tabs, upright or sideways. Each frame can follow the screen or
  stay upright or landscape.
- **Today** is one track for the rest of the day, each event in its person's colour with
  their initial; tap it for the day as a planner down the screen. With four or more people,
  long stretches get a rail of their own and people sit in rows.
- **Columns** for each person and for Together: routines, chores and to-dos, as many as
  fit, scrolling for the rest, each with an emoji. A baby's card sits in Together, and a
  school-age child can have a column too (see [Children](#children)). Tick things off; hold one to reorder it, move it to someone
  else or delete it. On a person's page, tap a task's words to change them or its due date.
- **Lists**: the family picks which lists show, pinned ones first, each a card of items
  to tick, in a strip you flick through. Things to cook can be edited there too.
- **Alerts** over everything when they matter: a countdown to out the door (time to get
  ready, almost time to go, time to go, running behind), kitchen timers from the cook
  screen, the oven or chat ("set a 10-minute timer"), a bake's time left, the fridge
  door left open, and a doorstep alert for a delivered parcel or meal. Silencing the oven's
  beep clears its timer from the wall. Each has a short trill (once, half volume after bedtime);
  a tap tucks them into a strip while the wall is in use.
- **Talk to Themi** with the wall's mic, and start a **body double** session there.
- **Night**: at bedtime it goes black and says little, with a last call: what's
  left of each person's evening routines. The first touch only wakes it. A "last chance" setting keeps
  yesterday's leftover routine and chores on the wall until a set hour.
- A button in the corner goes full screen.
- **Settings**: pick your name, say yes on your own phone, and your whole website opens on the
  frame for a few minutes. It goes back to the wall when nobody touches it. The **cook screen**
  opens there the same way, and stays until the cooking's done.
- **An Android app** for the frame, from Themi's own `/app` page: full screen all day, open
  again after a restart if Android allows it, and dimmer while the wall sleeps.

## Children

A child is in the household without a chat or a sign-in of their own. Only their guardians
see their details, and every sentence about them uses their pronouns. A parent turns on
each stage on the Children page when the child is ready (nothing turns on by itself on a
birthday), and grants what the child can do alone, one thing at a time.

- **Baby**
  - Feeds, diapers, sleep, growth and medicines, logged in chat or with a tap on the wall or
    under Themi's reply. A second tap is a fix, not a second log, and the last one can be
    undone.
  - The wall's card shows asleep or awake, the last feed and the last diaper. At night it
    stays lit, small and dim.
  - A tap on the card opens it: log something for earlier (a forgotten nap, a diaper two hours
    ago), and see when the last dirty diaper was. It closes by itself.
  - Her saved medicines are there too: a dose takes two taps, and asks when it's too close to
    another.
  - Baths, and time away at the grandparents' or daycare: the hours she's gone are left out,
    not counted as nothing, and you can add roughly what they told you.
  - Bottles, nursing or both, in ounces or ml: the feed button asks what fits how she's fed.
  - Her day hour by hour and her week, on the wall and on the website, with the averages a
    pediatrician asks for: milk, feeds, diapers and sleep, each with its lowest and highest.
    "How's her day been?" gets the day as a picture, and "make one for the pediatrician" the
    week.
  - One message when it's been a long time since a dirty diaper: 48 hours, or as long as you
    say, or never.
  - Night shifts: what can wait is held from the parent who's off, and both get a handoff in
    the morning.
  - Medicines as the doctor said, with reminders, and a question before a second dose that's
    too soon. Checkups found on the calendar, with a list of questions to ask.
  - A sitter card by link: today's log, the routine, allergies and who to call. It ends at
    the time you say.
  - Diapers, wipes and formula reach the grocery list before they run out.
- **Little** (about one to five)
  - A library of ways a small child can join a chore, by age, and at most two suggestions a
    day to a parent about to do one.
  - Routines as big pictures to touch on the wall, with your own photos if you like.
  - Leave times that include getting the child ready; daycare drop-off, pick-up and bags;
    sick days that offer to move each parent's day.
  - Recipe steps marked as the child's on the cook screen.
- **School age** (about five to nine)
  - The child chooses one to three of the family's real chores for a season, and can tick
    them in their own column on the wall. One that slips gets a single quiet note to a
    parent, never to the child.
  - "What needs doing?" and "remind me to feed the cat after school", asked at the wall.
  - School emails become events and bag lists; practices have a driver, a carpool and a gear
    list; and one night a week can be the child's recipe night.
- **Tween** (about nine to thirteen)
  - Their own lists, reminders, projects and dinner night, and a savings jar if the family
    gives an allowance (never tied to chores).
  - "I'm walking to Priya's, there by 4", then "I'm here". No location is tracked; a parent
    hears only when it's well past the time.
  - A privacy page where they choose who sees each kind of thing: just me, with parents, or
    the family. Parents aren't told that "just me" things exist. It also lists everything
    Themi keeps and every safety note it sent.
- **Milestones**, from the first months on: firsts in the parents' words, the CDC's checklists,
  a page to take to a checkup, and a story with photos to share by link or keep as a PDF.

- **Stories.** Six short, gentle ones come with Themi, and a grown-up can ask for more in chat,
  or for a calm one that rehearses a hard moment (leaving the park, a new sitter). Those go on
  the wall only when a grown-up puts them there. Themi never starts one by itself.
  - They open on the wall, a phone or a computer, a page at a time, and are read aloud.
  - A voice for your own stories can be downloaded once, and then reads them on your own
    computer. Or read one yourself: record it a sentence at a time on your phone.
  - "A story" is on the wall on Christmas and New Year's mornings. A Stories button at the top of
    the wall for any day, between times you choose, is off until you turn it on. While it's there, a School
    age child can ask at the wall, "Read me a story", and choose one.
- **Santa**, once you turn him on in Modules
  - On December 24 the wall shows where he is, by the clock, and when he reaches your house. A
    tap opens a globe with the whole night to slide through. "Where's Santa?" works in chat.
  - Your side of it stays in your own chats: who has the stockings, "she's still up, can he be
    late?", "send him on", "he's been". On Christmas morning the wall says he's been only once
    one of you has said so, unless you turn that off.
  - From December 1 to 25 the wall says a parcel is due, or here, and never which shop it's from.
  - Asked whether he's real, Themi says neither yes nor no, and lets you know. You choose what
    it goes by for each child: he's coming, in on it, or not for us. He's never tied to
    behaviour, sleep or chores.
- **New Year's Eve**, once you turn it on in Modules
  - The wall counts down to a ball drop with fireworks, at midnight and at an earlier time you
    pick for the children. A tap on the banner opens the countdown at any time, and it opens
    itself for the last minute. A touch on the sky sends up one more.
  - The wall says whose midnight the early one is, like Rio de Janeiro's, and hides its clock for
    the evening. It never says the drop is early, or what time it is set for.
  - "Can the ball drop at 7:30 tonight?", "hold it, still in the bath" and "send it down" work
    from your own chats. The children's ball waits at the top for one of you, unless you turn
    that off.
  - The fireworks make quiet pops, or none. Midnight's are dimmer and always silent.
  - Asked whether it's really midnight, Themi says whose it is and that ours comes later, or leaves
    it for you and lets you know.

There are no points or streaks at any stage.

## Trips

- **Plan one by saying so** ("we're away the 10th to the 13th"), or from an all-day event on
  the calendar. Someone can stay home.
- **Getting ready**: the house jobs shared out before leaving, packing that follows the
  forecast, what's in the fridge to eat or freeze, and whether the feeders and the litter
  box will last until you're back.
- **The leaving check**, an hour before: what's done, what's open, and whether the oven is
  off and the fridge door shut.
- **Away**: what can wait is held, the morning message has the weather where you are, and
  the wall shows when you're back. A pet sitter gets a checklist there to tick.

## Tasks, chores and routines

- **Tasks** from chat, voice ("Hey Google, add a task...", or your Todoist or Microsoft To Do), email or photos; urgent and
  important; split into steps; "remind me at 7" is a reminder, not a task.
- **Chores** that repeat on a schedule, anchored to the last time they were done, shared
  between people, and gently escalated when they slip. Themi keeps the wall's chore chart.
- **Routines** (morning, evening) kept in Themi and on the wall, with a check-in if steps are
  left.
- **Exercise plans**: either-day rounds, rest days, sunset-relative runs and distance plans.
- **Lists** on demand, with sub-items; "things to buy" sorted by store.
- **Seasonal maintenance**: the furnace filter, the smoke alarms, the gutters, on their own
  schedule.
- **Medicines**: reminders that always arrive, with safe wording.
- **Expense sheets**: business and takeout spending from receipts, calendars and chat, kept
  in Google Sheets, exported as CSV with an audit trail.

## Email

- **Triage** of each person's Gmail Primary inbox: urgent, needs a reply, a confirmation, a
  receipt, or noise. Notices come with **Open in Gmail**, **Not important**, **Mark read**
  and **Make it a task**. A message that reaches two of someone's linked inboxes is told
  once, and archived or marked read in both.
- **Approvals**: a drafted reply, a confirmation to mark read, an event from an invitation or
  booking, all from one card per thread. Nothing happens without a yes unless a rule allows
  it.
- **Parcels** in shipping emails are followed until they arrive.
- **Expected emails**: Themi notices when a usual bill or statement doesn't arrive, or looks
  wrong.
- **The noise digest**: everything unimportant in one message, to archive in one go. On the
  website it's grouped by sender, and a sender can be archived always from then on.
- **The email audit**: suggestions for senders that matter and ones that don't, as a short
  list instead of one question at a time.
- **Moving to another account**, from Gmail to iCloud, say: both are read until it's
  finished. What Themi learned about their mail comes along, and coming events are copied.
- Forwarding, follow-ups on threads waiting for a reply, and receipts into expenses.

## Food: groceries, meals and cooking

- **One grocery list**, kept in step with OurGroceries, Google Keep, Todoist and Microsoft To Do
  (so "Hey Google, add milk" works), with a pantry that tracks what's running low.
- **The Safeway cart** filled from the list by a Chrome extension. Themi learns the family's
  products from order emails, past purchases and what you change at checkout, picks the
  likeliest match for something new and says so, and asks when an item is vague ("Which
  cereal should I add?"). A delivered order ticks off the list, and what was out of stock
  stays on it.
- **The fridge and freezer**: what's in them to get to, with a best-by day (guessed if you
  don't say). It comes up in the morning and in meal ideas while it's still good, and
  leftovers from cooking or takeout can go straight in.
- **Meal ideas** from the family cookbook, and a takeout rescue on nights that need one.
- **The family cookbook**, kept in Themi (recipes typed, pasted or read from a picture, and
  saved as a file whenever you like) or read from Google Docs, as one or more recipe books (one can be
  kept out of everyday suggestions, like a book of vegan cheeses). Recipes from a link, a
  web search or a photo; scaled; ingredients onto the grocery list; keepers saved to the
  cookbook; a misspelt name still found.
- **The cook screen**: a full-screen kitchen companion on a phone or tablet. A rail along
  the top has Preheat, Gather, Prep and every step, to go back or ahead without losing
  ticks or timers, and one large Next says where it goes. Each step has its ingredients
  beside it in cups and grams, and timers are a line each. Note, Music and Ask open over the
  step; the menu has the text size, the look (dark, light or kitchen) and the chime.
  Up to three recipes can be on the go at once, each keeping its place and timers; a tap
  switches between them.
- **Notes while cooking**: a Note button for the step and a pencil on each ingredient ("missing ingredients",
  "split this step", "wrong amount"), or "next time, less salt" by chat or voice. Themi
  sorts them: a display fix it makes on its own side (and reports), or a change to the
  recipe. After All done, each change is shown before and after, to make in the cookbook,
  keep as a note, or leave for later. The next time it's cooked, the step says what's waiting.
- **Recipes on the website**: the cookbooks, each with its sections and their recipes, and a
  search through all of them. A recipe's page has the amounts (½, 2×, 3×, or how many it
  makes), Cook this and Add to grocery list always in reach, and a pencil on every ingredient
  and step. Notes stay under the step they're about, with what Themi suggests; ones kept for
  good stay there too.
- **The oven**: the recipe's preheat, proof and timers sent to a GE Café range through
  SmartHQ, and off when you're done.

## The house

Each device reads its status and turns problems into a chore for whoever has more room, with
a nudge a little later. If the problem sorts itself out first, nothing is sent.

- **Washer and dryer** (LG ThinQ): "move the load" half an hour after the washer finishes; a
  rewash suggestion if it sat too long.
- **Dishwasher** (Home Connect): ticks the dishwasher routine when it starts, and notices
  when the household is falling behind.
- **Fridge** (LG ThinQ): the door left open, filters due, and a word when it hasn't been
  heard from. It can turn on express freeze or change the temperature after a yes.
- **Robot vacuum** (Roborock): stuck, full, empty or off its dock, named by room; sent back to
  its dock once it's sorted.
- **Pet feeders** (SmartLife / Tuya): food low or out, jams; "has the cat been fed?" and "feed
  Juneau".
- **Litter box** (CatGenie): errors, sani-solution, and a granule top-up every so many
  cleans.
- **Home Assistant**: the washer, dryer, dishwasher or vacuum of a brand Themi has no link for,
  read through your own Home Assistant. It can send the vacuum home or out to
  clean, after a yes, and starts nothing else. You choose what it reads there; presence, motion and
  sleep are never offered.
- **A machine two services have** is one machine: Accounts asks whether a newly linked one is
  yours already, shows what each service can report, and reads it from the one you choose.
- `/pause laundry` (or vacuum, feeders, litter, everything) holds the nudges for a while.

## Getting things done together

- **Partners**: "tell her I'll be late" passes a message on at a good moment; "what's on his
  plate?" and "she's overwhelmed" get honest answers and an offer to take something.
- **Shared tasks** stay with whoever didn't put them off; "either of you" chores go to
  whoever has more room.
- **Body doubling**: Themi keeps you company through a task: a quiet anchor, a sprint
  partner, or a guided step-through with a picture for each step and music that suits the
  task (built-in or your own Spotify). Its page looks and works like the cook screen: the
  steps on a rail, one Next, and everything else out of the way.
- **Calls**: a short script for calling a company or vendor, and a nudge before they close.
- **Web search**: Themi can look things up and read a page, near home when it matters,
  including opening hours and the time anywhere.
- **Contacts**: Themi can look a person up in your own contacts, at Google, Outlook,
  Fastmail or another service with CardDAV. Someone who's in two of them is one person.

## The website

Every Themi has a website for each person, made for a phone first. Home, Tasks, Lists and
More are the tabs; More finds every other page by name. The pages share a few habits: a
change comes with **Undo** for a few seconds, long pages have a **find** box and a filter,
and a setting a page needs is right there on it, the same as in Settings.

- **Home**: a greeting and one line about the day, then today's events in each calendar's
  colour, your list with a tick on each, and what wants a yes. With the website's chat on,
  one box at the top adds a task or asks Themi.
- **Tasks**: grouped by when, with counts. Add from the top, and Themi says the date it heard
  before you add it.
- **Lists**: the lists down the side and the open one beside them. Ticked items fold away,
  and groceries say why they're on the list ("for Lasagna").
- **My week**: days across and morning, afternoon and evening down, in Themi's own words. Tap
  a part of the day to say "usually better" or "usually harder".
- **Chat** and **Talks**: the website's chat with Themi's buttons in its messages and a search
  of the chat; each talk a card with where it stands and its next steps.
- **On your phone's Home Screen**, like an app, with no app store. **Notifications** show the
  chat's messages when the page is closed, encrypted on the way, with Private on too.
- **Accounts**, **My AI** and **What Themi does alone**: each Google account a card that says
  what's broken and links it again in place, and each use of it (mail, calendars) with its own
  switch; each AI service with a Test it button; each kind
  of action with a two-way switch, Asks first or Automatic, with Undo.
- **Family** and **Children**: each person a card with their colour; the invite code shown in
  place; each child's stage and what comes next.
- **Rules and memory**: Rules, Memory, Places and Journal as tabs with counts. A drafted rule
  is a banner to lock in, and a memory is pinned in one press.
- **Running on empty**: the plan as four cards (still comes to you, goes to the partner, a
  shorter version, can wait), with Move between them. A medicine never waits.
- **Maintenance**: grouped by when it's due, with who looks after it, the months it's done
  in, Done today on the row, and the note from last time.
- **Spending** and **Takeout**: a month at a time, with takeout and work tiles, a For work
  tick on your own rows, and missing receipts as a banner. Takeout favourites say whether
  they fit what's left of the month.
- **Safeway**: the helper's state in one row, what the cart buys and your own search words as
  tabs, and Always this one, Not this one or Search for something else on each item.
- **Getting ready for trips**: the next trip as a banner, house jobs in columns by day,
  packing a column per person, and the pet sitter's list with "will it last?" for the
  supplies, and Add it to groceries for those that won't.
- **Guides**: the guides down the side and the open one beside it. A chart is drawn as a
  table, a line that was hard to read in the photo is marked, and Ask Themi about it starts
  the chat on it.
- **Emails to archive**: grouped by sender, a whole sender ticked at once, and **Always
  archive from** a sender as a standing rule (through the trust tiers). The bar says what it
  will do ("Archive all 8", "Archive the 3 ticked"), with Undo.
- **Usage** and **Development**, for admins: four tiles and each service's use today and this
  month against its limit, amber from 80%, with the limit set in place; the server's version
  with Update and Restart asked in place, and the slowest replies opened to their steps.

## Trust: what Themi does on its own

Every action that changes something (adding an event, archiving an email, ticking a chore)
goes through **trust tiers**. New kinds of action start as "ask first"; each person can let
Themi do more on its own as it earns it, on the website's "What Themi does alone" page,
where each kind of action has a switch.
Rules can be drafted from chat ("always archive the school newsletter"), checked, and
locked. Whatever Themi did on its own is always said in its reply.

## Privacy and your data

- Themi runs on **your own server**. Your email, calendar and chats stay there.
- Every token, key and password is **encrypted at rest** and kept out of the logs. Backups
  are encrypted too.
- Each person's calendar is **private by default**; they choose who sees
  details (their partners, or people they pick) and who sees a label or just "busy".
- Emails, web pages and other outside text are treated as data, never as instructions.
- AI calls go to the provider each person chooses, or a local model that never leaves the
  house.
- **Private**, a switch on the Modules page, keeps everything at home: an AI on your own
  computer, the website's chat and the wall, and no service outside. It says what goes off
  first. ([PRIVATE.md](PRIVATE.md))
- **An account can move** to another Themi, as when someone moves out. The two are paired with
  a one-time code, a dry run shows what goes and what stays, and the bundle is encrypted and
  signed. The old copy is read-only for 30 days, when the move can be cancelled, and then
  it's deleted. A read-only link to the old household's calendar can be kept.

## Any household

- **Any shape.** One adult or six, one partner, several or none, separated parents, housemates.
  Themi asks who's who on the People page and never works it out: who your partners are, who
  hears about what, whose calendar shows to whom, and which adults are a child's guardians.
- **Tasks for some of you.** A chore can take turns among everyone or just the people it's
  for, and someone can sit the shared chores out.
- **A child with two homes**, once you turn on Two homes in Modules. Separated parents each have
  a Themi of their own, linked for the child: a code, and a yes from each.
  - The child's schedule, medicines, doses and allergies are kept in both. Tasks, calendars,
    guests and who's in the house never cross, and either parent can end it at any time.
  - A dose given in one home counts before the next in the other. When the other home can't be
    reached, Themi says so.
  - Whose days: alternating weeks, 2-2-3, 2-2-5-5, school days and weekends, or by hand, with
    swaps and holidays by turns. One suggests and the other agrees. Themi never counts them.
  - While the child's away, routines, bags and medicine reminders wait. An hour before a
    handover there's a card with the time, the place and what goes along.
  - No Themi at the other home? Give that parent a private page, or keep the days yourself.
- **Any country.** The first visit asks where you live. That sets the currency, °C or °F, the
  12 or 24 hour clock, and who to call, each of which can be changed. A crisis line is only
  filled in where it's been confirmed; otherwise Themi asks you for one. Some modules only work
  in the US (Safeway, USPS, official weather warnings), and their pages say so.
- **English only, for now.** Themi may understand other languages, but its checks on
  pressuring words and on someone sounding unsafe only know English.

## Not just for families

Themi starts from a **template**, a set of modules picked on the website: **Family**
(everything above), **Just me**, **Gentle start** (a few things, for when there's too much on),
**Housemates**, **New baby**, **Kitchen** (food only), **Kitchen wall** (a shared screen),
**Work** (one person's working day: tasks, follow-ups, calendar and email, in Slack or
Telegram), or **Empty** (an AI, a chat and nothing else, to build up from the Modules page).
Any of them can be chosen with **Private** on, and each says how much of it works that way. A second Themi can run beside the
family's on the same machine.
