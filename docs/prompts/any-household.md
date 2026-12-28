# Any household: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| HH1 | Any household: quick fixes: our names and Telegram in what everyone sees | Any household | [x] |
| HH2 | Any household: test households that aren't ours | Any household | [x] |
| HH3 | Any household: who's who: partners, and who to tell | Any household | [x] |

### HH1 · Any household: quick fixes: our names and Telegram in what everyone sees
Status: [x] (2026-12-28)
Depends on: none
Read first: [the audit](research/family-assumptions.md), T1, D2, D4, P1 and P2.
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
Read first: [the audit](research/family-assumptions.md), "Why the tests don't catch this"; `tests/fixtures/family.py`.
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
Read first: [the audit](research/family-assumptions.md), H1; `burnout.py`, `burnout_medicine.py` and `unsafe.py`, each one's `partner`.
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
