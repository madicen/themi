# Any household: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| HH1 | Any household: quick fixes: our names and Telegram in what everyone sees | Any household | [x] |
| HH2 | Any household: test households that aren't ours | Any household | [x] |
| HH3 | Any household: who's who: partners, and who to tell | Any household | [x] |
| HH4 | Any household: calendars shared with chosen people | Any household | [x] |
| HH5 | Any household: guardians are chosen | Any household | [x] |
| HH6 | Any household: tasks shared by some of the house | Any household | [x] |
| HH7 | Any household: "Either of you" said for any number | Any household | [x] |
| HH8 | Any household: the model's tools for any household | Any household | [x] |
| HH10 | Any household: the family group on any surface, for any group | Any household | [x] |
| HH11 | Any household: two homes: the design | Any household | [x] |
| HH12 | Any household: country, money and units | Any household | [x] |
| HH9 | Any household: neutral examples in what the model reads | Any household | [x] |
| HH15 | Any household: linking a child between two homes | Any household | [x] |
| HH16 | Any household: the child's shared record | Any household | [x] |
| HH17 | Any household: the double-dose guard across homes | Any household | [x] |
| HH18 | Any household: whose days | Any household | [x] |
| HH19 | Any household: what waits while the child is away | Any household | [x] |
| HH20 | Any household: handovers | Any household | [x] |
| HH21 | Any household: holidays between homes | Any household | [x] |
| HH22 | Any household: a page for a parent with no Themi | Any household | [x] |

### HH1 · Any household: quick fixes: our names and Telegram in what everyone sees
Status: [x] (2026-12-28)
Depends on: none
Read first: [the audit](../research/family-assumptions.md), T1, D2, D4, P1 and P2.
- The persona names the surfaces this Themi has, not "over Telegram" (family and empty templates).
- The recipe picture's label is the household's name ("THE MADICENS' RECIPE" for us), shortened when it's long.
- "That link doesn't open her story any more" goes through `spoken()`. The "Who to call" hint, the weather
  sample and the Tween guide use made-up names.
- The converter: "Help her get dressed" and "Bring her inside" come out right for he and they (failing tests first).
Energy: none.
Tests: the persona with only the web chat, only Slack, and both; the label for a long and an empty name;
the new `test_spoken.py` cases.

Notes: the persona has a `{surfaces}` place, filled from `ChannelSet.in_words()`. With Telegram only
it reads as before. `card_svg` takes the household's name; with none it's "FAMILY RECIPE", which is what the
picture goldens now have. The converter knows "help/let her <verb>" and "bring/drive her home"; "bring her bag"
stays a possessive. A line with a verb it doesn't list still reads as a possessive.

### HH2 · Any household: test households that aren't ours
Status: [x] (2026-12-28)
Depends on: none
Read first: [the audit](../research/family-assumptions.md), "Why the tests don't catch this"; `tests/fixtures/family.py`.
- Fixtures beside `family`: `solo` (one adult, a child who goes by they), `triad` (three adults, all partners,
  a son), `lodgers` (a couple and a housemate) and `two_homes` (separated parents, one child). All on the web chat.
- A scenario runs a day in each: the morning message, a chore, the wall, burnout mode. It asserts what's right
  today; what's wrong is listed in Notes for the prompt that fixes it, with no expected failures left in.
Energy: none.
Tests: these are the tests.

Notes: done with HH3, which needed it. `tests/fixtures/households.py`: a `House` (its app on the website's chat, with the
wall) and `solo`, `triad`, `lodgers` and `two_homes`; the last is a pair, a Themi for each home, as Michael decided
since. `tests/scenarios/test_households.py` runs the day in each. What the day found wrong was the audit's list and
nothing new: a lodger told of a medicine (HH3), a private calendar shown to all (HH4), a lodger made a guardian (HH5).

### HH3 · Any household: who's who: partners, and who to tell
Status: [x] (2026-12-28)
Depends on: HH2
Read first: [the audit](../research/family-assumptions.md), H1; `burnout.py`, `burnout_medicine.py` and `unsafe.py`, each one's `partner`.
- Two things kept apart. **Partners**: a tie between two adults, any number each, there once both have said yes.
  **People to tell**: each person's own ordered list for burnout mode and for "Tell ...", from any adults here,
  each with what they may hear (a medicine, tasks to take on, wanting company). Only its owner sees or changes it.
- With nobody on the list, nobody is told and nothing is handed on (Michael, 2026-12-28); burnout mode says so
  when it starts, and offers to choose someone.
- When someone sounds unsafe, there's a button for each person on the list (at most three), or none. Never a
  guess, and never someone added by another person.
- The move: a household with exactly two adults today keeps what it has (each is the other's partner and person
  to tell), so our medicines don't go quiet. Any other household starts with none, and is told once.
- A new table declares its owner (`themi.migration.ownership`); ties go when a member leaves.
Energy: none; who is told never says why.
Tests: a lodger is never told; two partners, one resting; an empty list; the move for two and for three adults;
one-sided asks; what the other adults can't see.

Notes: `store.ties` (`themi/accounts/ties.py`): partners, and each person's own list of who hears of a medicine, takes tasks
on, or can be told they'd like company. The page is "Your people" (`/people`), under My settings on More; the ask to be
partners comes in chat with Yes and No. Migration 0227 keeps two adults as they were. With three or more nobody's told
until they choose, and each hears so once (`change_notices`, which HH4 uses too). `BurnoutPreferences.medicine_told`
stays as the switch for the whole of it. A new household of two starts with nobody chosen, and burnout mode says so.
Goldens: the three routes, the `people.changes` job, the `partner_ask` button and `start_burnout`'s words.

### HH4 · Any household: calendars shared with chosen people
Status: [x] (2026-12-28)
Depends on: HH3
Read first: [the audit](../research/family-assumptions.md), H2; every reader of `calendar_details`.
- "Who sees what's on my calendars": just me, my partners, or people I pick. One method answers "may A see B's
  details", and every reader uses it (chat, day summary, travel, the wall, feedback).
- The wall is seen by everyone at home, guests too: showing details there is its own switch.
- The move: "Me and my partner" becomes that partner in a two-adult household. With three or more it becomes just
  me, and its owner is told, since it was sharing more than it said.
Energy: none.
Tests: `lodgers` and `triad` through each reader; the wall switch; the move.

Notes: Whose calendars each person sees is `calendar_viewers` (core migration 0228), chosen by the calendar's owner on People; `CalendarPreferences.seen_by()` is what readers ask. The wall shows details only with `wall_details`, off for a new household; ours keeps it on by the migration. Everyone else sees "busy".

### HH5 · Any household: guardians are chosen
Status: [x] (2026-12-28)
Depends on: HH2
Read first: [the audit](../research/family-assumptions.md), H3; `AccountStore.create_child`.
- Adding a child asks who the guardians are. The person adding is ticked, and nobody else.
- Taking back a guardian added by mistake doesn't need that person's yes in the first day; after that, as now.
- Guardians of today's children stay as they are.
Energy: none.
Tests: a lodger isn't one; four guardians; the first day and after; a child always keeps one.

Notes: `create_child(guardians=...)` with a tick for each adult on the Family page, none preselected when there are more than two. An adult ticked by mistake can be taken back the same day.

### HH6 · Any household: tasks shared by some of the house
Status: [x] (2026-12-28)
Depends on: HH2
Read first: [the audit](../research/family-assumptions.md), H4; `tasks.py` (`either`, `shared`, `open_for`) and `cozyla_chores.py`.
- A task can be for a chosen set of people: on their lists only, done by any one of them. `either` and `shared`
  become "everyone's" sets, so nothing of ours changes. Overdue chores escalate to a chosen set too.
- Cozyla: a chore for two of three people stays theirs, both ways.
- The wall's Together column shows whose it is when it isn't everyone's.
If it's too large, split it: the board first, then the wall, Cozyla and pictures.
Energy: matching weighs only the people in the set.
Tests: two of three; someone leaving the house; the Cozyla round trip; our golden files unchanged.

Notes: A task can be for some of the adults: `tasks.for_some` (core migration 0229, tasks being the core's table) and `task_people` (the task module's own). `Task.together` is what every reader asks; `for_some` empty still means the whole house, so ours is unchanged. `set_task_schedule` takes `among`, `assign_to` several names.

### HH7 · Any household: "Either of you" said for any number
Status: [x] (2026-12-28)
Depends on: HH6
Read first: [the audit](../research/family-assumptions.md), H5.
- One helper gives the words by who's meant: nothing or "you" for one, "either of you" and "both" for two,
  "any of you" and "all of you" for more, or their names for a set. Every place in H5 uses it, templates too.
- A solo household never reads "your partner" or "you both", and isn't offered what needs someone else.
- `make lint` fails on "either of you", "both of you" and "you both" outside the helper.
Energy: none.
Tests: each household in HH2; ours is word for word the same.

Notes: `themi/accounts/together.py` says "Either of you", "Any of you", "Both"/"All of you" and headings from who it's for. `tools/check_words.py`, in `make lint`, fails on the two-adult words written by hand (`words-ok` on the line excuses one).

### HH8 · Any household: the model's tools for any household
Status: [x] (2026-12-28)
Depends on: HH3, HH7
Read first: [the audit](../research/family-assumptions.md), H6 to H8; `themi/core/partner.py`.
- `whose` and `assign_to` take names from the family list, "me" or "everyone", in place of `partner` and `both`.
  The old values are still read, for messages under way.
- "My wife", "him" and "in-laws" mean the one partner they fit; with more than one, Themi asks which. A pronoun
  after a child or someone else was named isn't the partner.
- `tasks_i_could_take` takes a name. Night shifts go round any number of guardians in the order they choose.
- "We" follows who was spoken of, else everyone who shares the household's chores.
Energy: the night and shift inputs go to whoever was on, as now.
Tests: unit tests for one, two and three partners; evals for `triad` and `solo`; ours don't get worse.

Notes: `core/partner.py` finds who's meant: one partner, several (it asks which), or none (it says so). Tools take a name, "me" or "everyone"; the old "partner" and "both" are still read. Chores can be kept out for a person (`shares_chores`), and night shifts run for any number (the baby module's migration 0009). Four eval cases, with setup steps `adult` and `alone`.

### HH10 · Any household: the family group on any surface, for any group
Status: [x] (2026-12-28)
Depends on: HH3
Read first: [the audit](../research/family-assumptions.md), T2 and T3; `family_group.py`, `Outbox.group_members`, the liaison's alignment questions.
- A shared question goes to the people it's for, on each one's own surface, with the answers shown to all of them.
  A linked Telegram group is one more place for it. Nobody is counted as in the group for being on Telegram.
- It's asked of chosen people, not always everyone, and settles when they've answered or after a week.
- `themi init` and `themi invite` print the website's way to join as well.
- This gives KT3 and KN1 a choice that isn't Telegram; that's still Michael's to decide.
Energy: it waits for a moment that suits each person, one by one.
Tests: web chat only; a mix of surfaces; three answers of four; our Telegram group as before.

Notes: The family group keeps who's in it (core migration 0230), checked with Telegram when it's linked. Something for people who aren't all in it goes to each in their own chat, with each answer kept, and is settled by the daily job `liaison.settle`. So a question with no group linked is now asked, where before it wasn't (one test of the old behaviour was changed to say so). `themi init` and `themi invite` print the website's join link as well as Telegram's.

### HH11 · Any household: two homes: the design
Status: [x] (2026-12-28)
Depends on: HH4, HH5
Read first: [the audit](../research/family-assumptions.md), H10; `themi/migration/family_link.py`; the Children Master Plan's "Rules every children's plan keeps".
For separated parents who share a child. Decided (Michael, 2026-12-28):
- **Each home has its own Themi**, with a link for the child: signed, as the family link is, and ended by either
  side. There's no shared Themi as a step before it.
- **Shared by default:** the child's schedule, medicines and allergies, and nothing about either home. Anything
  more is a parent's choice, for what's in their own Themi.

For the design to work out: how two Themis agree they mean the same child; which copy wins when both change
something; what a home shows when the other can't be reached (a dose it can't check is said, never assumed not
given); what each keeps when the link ends; and a parent whose other home has no Themi.

Kept throughout: neither parent sees the other home's tasks, calendar, guests or routines; a dose given in one home
counts in the other's double-dose guard; Themi never says who is late, does more or has more nights; and either
parent can export what's kept about the child.
This prompt writes the design doc and the prompts that build it (the schedule between homes, what's on when the
child is away, handovers, holidays).
Energy: for the design to answer, by the plan's checklist.

Notes: The design is [Themi Two Homes Plan](https://claude.ai/artifact/8rGe1i38tB6qjGw7P4cGj8), listed in [DESIGN_DOCS](../DESIGN_DOCS.md), and the prompts that build it are HH15 to HH22. They wait for Michael to agree the plan, which ends with four open questions. HH15 to HH17 (the link, the shared record, the double-dose guard) come first.
- It answers what this prompt asked: a code one parent gives the other, then "Is this the same child?" on both sides; doses are never overwritten and the longer interval is used while the homes differ; a home that can't be reached is said, with when it was last heard from; each keeps its copy when the link ends; and a private page for a parent with no Themi.

### HH12 · Any household: country, money and units
Status: [x] (2026-12-28)
Depends on: HH1
Read first: [the audit](../research/family-assumptions.md), section 5; `currency.py`, `weather.py`, `airports.py`, `unsafe.py`'s settings.
- The household has a country, asked at the first visit, with no time zone or country preselected. It sets the first
  values of the home currency, °C or °F, metric or US measures, the 12 or 24 hour clock, and the crisis line and
  emergency number, which are shown to be checked. A country with no known line asks for one; never 988 by default.
- Amounts are kept in the home currency with its own sign and decimals. A currency can't change once there's
  spending in it. Weather thresholds are said in the units chosen.
- Modules that only work in some countries (Safeway, UPS and USPS keys, US weather warnings) say so on Modules.
- Our household becomes US with the values it has now.
If it's too large, split off money.
Energy: none (weather's inputs keep their meaning in either unit).
Tests: a UK, a Canadian and a Japanese household (no decimals); ours unchanged.

Notes: Done as one prompt, money and the clock included.
- `themi/region.py` is asked by everything that writes a time of day or an amount (`clock`, `money`); `accounts/region.py` keeps the settings ("Country and units", under Household) and tells it at the start and on every change. Core migration 0231 makes the household that's here a US one, with the numbers and units it had.
- The first visit asks the country and time zone with neither picked, then shows the crisis line and emergency number to be checked (`/claim/numbers`). `themi init` asks the same.
- Crisis lines are filled in only where a search on 2026-12-28 found the service or its government confirming the number and that it answers at any hour: US, CA, GB, IE, AU, NZ, JP, FR, DE, ES, NL. The numbers come from search results, not a call to each. Anywhere else asks for one, and with none Themi points to findahelpline.com.
- "Call or text" was said of every line, which isn't true of most: whether it takes texts is its own setting, with another service to text (SHOUT to 85258). The sitter's page had 911 written in; it's the household's number now.
- Amounts are still kept in hundredths, for every currency; one with no decimals is only written without them. A sign several currencies share is the household's own ("$" in Canada). The currency can't change once anything's been spent, saved in a jar, or read from an email.
- Weather thresholds are kept in US units and shown and typed in the household's. Metric or US measures is one setting with °C or °F, as only the weather uses either; recipes keep their own.
- Follow-ups: an account moved between Themis with different currencies keeps its figures as they are, so $40 would read as £40 (the bundle doesn't say its currency). The oven's temperatures stay in °F, as the range gives them. Two defaults stay sized for dollars: a takeout order's cap (60) and how much more counts as an unusual payment (20).
- Two tests of the old behaviour changed: weather's own unit setting is empty by default (the household's), and the setup tests answer the new questions.

### HH9 · Any household: neutral examples in what the model reads
Status: [x] (2026-12-28)
Depends on: HH8
Read first: [the audit](research/family-assumptions.md), D3 and P3.
- Tool descriptions, prompt rules and samples use a small made-up cast, of mixed pronouns and households, and say
  "the child" where they said "she".
- `make lint` fails on our names, pets and employers in live strings under `src/`.
- Run the evals before and after: these words steer the model. Keep both results in Notes.
Energy: none.
Tests: the lint check; the evals.

Notes: Examples use a made-up cast (Dana, Eli, Robin; Wren and Theo; Biscuit, Olive and Pepper), and `tools/check_words.py` fails on ours (`words-ok` on a line excuses one).
- The 54 behaviour evals this and HH8 touch, on `gemini-3.5-flash-lite`: 51 passed before the rewording, 53 after. The three that failed before pass now. `triad-which-partner` newly failed (it searched the journal before asking which partner), so `relay_to_partner`'s description now says to call it with their own word when it could be more than one.

### HH15 · Any household: linking a child between two homes
Status: [x] (2026-12-28)
Depends on: HH11, MG6
Read first: Themi Two Homes Plan, "What's shared" and "The same child"; `themi/migration/pairing.py`, `family_link.py`.
- "Link with another home" on the child's page, for a guardian: a code good for 15 minutes and one use, entered with the
  other Themi's address; then each side is asked "Is this the same child?". Nothing crosses until both say yes.
- Only what the plan's table lists is answered; anything else is refused by the home that has it. More is a switch each.
- Ending it from either side, as the plan says: copies kept, told once, and never who ended it.
Energy: none: nothing about energy crosses.
Tests: two Themis in one test, on fakes: linking, a wrong child, a refused request, each side ending it.

Notes: Built as the module "Two homes" (`two_homes`), turned on in Modules like Santa; the page is "The other home" on the child's card.
- It needs Children, Account moves (whose keys sign everything) and Baby (which keeps doses and medicines, for the Little stage too).
- Only https addresses. Every message and answer is signed and good for five minutes, and an answer names the message it's for.
- Switches to add: names on doses, growth, a day's log, the daycare bag, milestones. None for sizes or school notes, which Themi doesn't keep.
- What comes from the other home is for the guardians, until one ticks "Everyone here sees". The exception is a dose given there: it always shows where a dose is about to be given, on the wall and the sitter card too, since a second dose is what could hurt.
- Telling the other home that a link ended is tried for 30 days.
- **Setup:** each home turns the module on, and each Themi needs an https address the other can reach.

### HH16 · Any household: the child's shared record
Status: [x] (2026-12-28)
Depends on: HH15
Read first: Themi Two Homes Plan, "What's shared" and "Keeping two copies"; `baby_doses.py`, `baby.py`'s and the later stages' `allergies`.
- Medicines, doses and allergies kept in both homes: signed changes with ids of their own, sent as they're made and in order
  after a gap, and a missing one asked for.
- Which change wins is the plan's table: doses are never overwritten, an allergy taken away only by a guardian
  in each home. While the homes' intervals differ both are kept and shown, until a guardian in each home agrees one
  (Michael, 2026-12-28: Themi asks, and never picks the longer one itself).
Energy: none.
Tests: each row of the table, both ways round; a week apart, then together again.

Notes: `two_homes_record.py`: each home numbers its changes and names the one before, so one lost (or a Themi put back from a backup) is noticed and sent again.
- The guardians get one message listing what the other home changed.
- A new link starts with the last 30 days of doses.
- The Allergies setting is for every child of a home, so it crosses only while there's one child; with two, a guardian adds each on the page.
- The plan's "a correction is an entry of its own" has nothing to do yet: Themi has no way to correct a dose, only Undo.

### HH17 · Any household: the double-dose guard across homes
Status: [x] (2026-12-28)
Depends on: HH16
Read first: Themi Two Homes Plan, "Doses"; `ChildMedicines.near_dose`, `remind_due`.
- Before a dose is logged or a reminder sent, the other home is asked, for 30 seconds at most (Michael, 2026-12-28).
  A dose there counts here, said as "at the other home" unless that parent turned names on.
- While the homes' intervals differ, Themi shows both and asks before each dose.
- When it can't be reached that's said, with when it was last heard from; never assumed not given, and never refused.
- Two doses found afterwards: the guardians in both homes are told at once, with both times and who to call.
Energy: none. Its message is urgent, through quiet hours, as a dose reminder is.
Tests: each row of the plan's table; the other home answering late; a link that has ended.

Notes: `two_homes_doses.py`, behind `ChildMedicines.elsewhere`. The other home is asked for 30 seconds at most, from chat, the wall and a reminder's button.
- After a dose there, "Given" asks "Did you give another one?" with [Yes, log it]; two parents in one home are still told "Not logged again".
- Two doses too close are told only while it could matter: within 48 hours.
- After a link ends, a medicine both homes had says at each dose that the other home's aren't known, until it's stopped.

### HH18 · Any household: whose days
Status: [x] (2026-12-28)
Depends on: HH15
Read first: Themi Two Homes Plan, "The schedule between homes".
- A pattern of days between named homes, suggested by one parent and agreed by the other; none is the default. Swaps with
  [Yes] and [Not this time], and no reason asked.
- It works with no link too: then it's one parent's own.
- The child's shared schedule on the calendar and the wall, with no address of either home.
- From the teen stage the child sees both homes' schedule in their own chat: whose days, handovers and appointments,
  and nothing more than the link carries (Michael, 2026-12-28).
Energy: "child here", each parent's own switch, off to begin with; learned, never assumed.
Tests: every pattern; three homes; a swap across a month's end and a clock change; a teen's chat, and a tween's without it.

Notes: `two_homes_days.py`, `two_homes_entries.py`; the page is "Whose days" (`/children/days`), linked or not.
- A pattern is a round of days, each with a home's id, so a third home fits: every third week, or by hand. What counts for a day: a swap, a holiday, the pattern; of two of a kind, the last agreed. The handover's hour is the clock's, on either side of a clock change.
- A yes counts if it was said before the day was over, though it's heard late. A suggestion answered on the page isn't sent afterwards.
- The schedule both see: checkups and activities found on the guardians' calendars, daycare days, and what a guardian adds. A place that's this home is left out. The other home can suggest another time for one, with buttons and no text box.
- The wall has a line on where the child is; entries from the other home are on it only when "Everyone here sees" is on (or everyone here is a guardian). With no link the days are the parent's own, and shown.
- Chat: `whose_days`. It never counts or compares the homes.
- **Teens:** there's no teen stage or chat yet (KN1 is waiting), so what a teen would be told is written and tested (`two_homes_talk.for_the_child`), and says nothing before that stage. A line in KN1 has its chat use it.
- Energy: the condition `child_here`, learned, and only for a parent who turns on "Days with my child here".

### HH19 · Any household: what waits while the child is away
Status: [x] (2026-12-28)
Depends on: HH18
Read first: Themi Two Homes Plan, "While the child is at the other home".
- Routines, cues, bags, school runs and medicine reminders for the child wait, and start again at the handover.
- Nothing counts the days apart, and the morning message doesn't bring it up unless asked to.
Energy: none new.
Tests: a scenario over a week with two handovers; a medicine reminder goes to the home the child is at.

Notes: `Children.with_us(child, moment)` is what everything asks; with no days set, or no module, a child is always here.
- Waiting: cues, picture routines and the check of a routine done with the child, daycare's drop-off, pick-up and bag, the school bag list, job slips (and none about a job that came due while away), activities' gear and leave times, getting-ready time, the baby's card and the diaper gap. Hours away are left out of the day's and night's totals, as time at the grandparents' is.
- A medicine reminder is left to the other home only once that home has been heard from since the days last changed. Otherwise both remind: twice is better than not at all.
- "Say where my child is in my morning message" is each parent's own switch, off to begin with.

### HH20 · Any household: handovers
Status: [x] (2026-12-28)
Depends on: HH17, HH18
Read first: Themi Two Homes Plan, "Handovers".
- A card an hour before: the time and place, what goes along, and any medicine that travels with the child.
- The other home shows the last doses and the next ones due. Nothing says whether anyone was on time.
Energy: none. A time-bound kind, sent at its time.
Tests: both sides of one handover; one changed on the day.

Notes: `two_homes_handover.py`. The card goes to the guardians at the home being left; the other home's go only when there's a medicine, with when each was last given and is next due.
- The kind goes at its time, through quiet hours, as leave times do.
- One moved on the day gets a card for its new time. What goes along is one list for each child, on the page, and doesn't cross.

### HH21 · Any household: holidays between homes
Status: [x] (2026-12-28)
Depends on: HH18
Read first: Themi Two Homes Plan, "The schedule between homes", Holidays.
- The parents' own list, each year or taking turns by year, before the pattern. Themi suggests none.
Energy: none.
Tests: turns over three years; a holiday across a handover.

Notes: In `two_homes_days.py`: a date, or the first to fourth or last weekday of a month, for 1 to 31 days, one home's each year or by turns from a year.
- One with the same name takes the old one's place. Holidays that move by another calendar aren't worked out: a swap does for those.

### HH22 · Any household: a page for a parent with no Themi
Status: [x] (2026-12-28)
Depends on: HH17, HH18
Read first: Themi Two Homes Plan, "Ending the link, or never having one"; `baby_sitter.py`.
- Like the sitter card: a private link, no account, ended at any time. Medicines, last doses, allergies and the schedule;
  a dose can be logged there, and the guard counts it.
Energy: none.
Tests: a dose logged there stops a second one here; an ended link shows nothing.

Notes: `two_homes_card.py`, page `/other-home/<link>`: made on "Whose days", shown once, with no end date. A new one ends the old, and so does linking the homes.
- It never names anyone here: "given at the other home", "with you".
- A dose too close is asked about, and can still be written down; then the guardians here are told, as for two linked homes.
- With no page either, a parent says it in chat (`given_elsewhere`: "he had Tylenol at his dad's at noon"). Once linked it isn't used, as the other Themi sends its own.
- "Get the copy" on the same page is everything kept about the child as a text file, which says it isn't a legal record. The child's own account (chat, journal) and what a tween keeps to themselves are left out.
