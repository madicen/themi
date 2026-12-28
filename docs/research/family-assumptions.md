# What in Themi only fits our family

As of 2026-12-28, at commit 2f53aa74. An audit of `src/`, `extension/`, `deploy/` and the
installer's docs for things that would get in the way of a household unlike ours. Nothing was changed.

## In short

Themi is closer than expected on pronouns, and further than expected on household shape.

- **Pronouns are mostly solved.** Each person has their own (F87), and nearly all text goes
  through `spoken()`. Two texts miss it, and the converter gets some sentences wrong.
- **"Partner" is the biggest problem.** There is no record of who is whose partner. With three
  or more adults, Themi treats the first other adult added as the partner, or shares with all of
  them. That includes private things: medicines, calendars, a crisis.
- **Telegram is mostly optional**, but the persona still says every chat is on Telegram, and
  the family group exists only there.
- **Our names and lives are in the shipped code**: on every recipe picture, in what the model
  is told, and in one case a relative's home address.
- **It's a US product** in money, carriers, groceries, airports and language.

| Household | How it does today |
| --- | --- |
| Two adults, with or without children, in the US | Works |
| One adult | Works, but is told about "either of you", "your partner" and "you both" |
| Three or more adults (grandparent, housemates, grown child) | Private things can reach the wrong person |
| Separated parents | Not possible to set up properly: one household, and every adult is a guardian by default |
| No Telegram | Works, without the family group |
| Outside the US | Works in English, with dollars and several features that find nothing |

Severity: **High** gives a wrong or private result, or blocks the household. **Medium** is
visibly wrong. **Low** is awkward, or only the model sees it.

## 1. Household shape

### High

**H1. The "partner" is whoever was added first.**
[burnout.py:343](../../src/themi/standard/burnout.py#L343) and
[unsafe.py:203](../../src/themi/core/unsafe.py#L203) both take the first other reachable adult by
id. In a probe with Erin, her husband and a lodger, the lodger's "partner" was Erin in both.
So, for a household of three or more:

- In burnout mode, an unanswered medicine is told to that person after two hours, by default
  ([burnout_medicine.py:151](../../src/themi/standard/burnout_medicine.py#L151)). Their tasks go there too.
- When someone sounds unsafe, the button offers that one person, with no choice of who. It
  isn't sent until they tap, but it could name a housemate or someone they're afraid of.

**H2. "Me and my partner" shares a calendar with every adult.**
[calendar_view.py:90](../../src/themi/core/calendar_view.py#L90) offers "Just me" or "Me and my
partner", but [busy.py:533](../../src/themi_google/connectors/gcal/busy.py#L533) shows the details
to any adult member. The probe confirmed the lodger sees Erin's. The setting's words are untrue
for three or more adults. (The default is "Just me".)

**H3. Every adult already in Themi becomes a new child's guardian.**
[store.py:546](../../src/themi/accounts/store.py#L546) adds them all when a child is added (not adults who join later). A lodger or
a new partner gets the birth date, health notes and stories. Removing them needs every
guardian's yes, theirs included.

### Medium

**H4. A shared task is for everyone or for one person.** `either` and `shared` are yes/no
([tasks.py:210](../../src/themi/standard/tasks.py#L210)), and `shared` puts it on every adult's list
([tasks.py:504](../../src/themi/standard/tasks.py#L504)). "Mum or Dad, but not Grandma" can't be kept.
A Cozyla chore for two of three people becomes everyone's
([cozyla_chores.py:186](../../src/themi_cozyla/cozyla_chores.py#L186)).

**H5. Text says two people, whatever the number.** One adult reads about someone who isn't
there; three read "both".

- "Either of you": the wall ([wall_view.py:1313](../../src/themi_home/wall_view.py#L1313)), the
  tasks picture ([task_card.py:43](../../src/themi/standard/task_card.py#L43)), trips
  ([trip_pages.py:108](../../src/themi_home/web/trip_pages.py#L108)), school jobs
  ([school.py:257](../../src/themi_home/school.py#L257)).
- "Both of you": overdue chores ([tasks.py:144](../../src/themi/standard/tasks.py#L144)), doses
  ([baby_doses.py:399](../../src/themi_home/baby_doses.py#L399)), the diaper-gap setting
  ([baby.py:110](../../src/themi_home/baby.py#L110)).
- "You both": the family group ([liaison.py:536](../../src/themi_home/liaison.py#L536),
  [telegram.py:112](../../src/themi/channels/telegram.py#L112)).
- "Your partner": burnout settings ([burnout_plan.py:92](../../src/themi/standard/burnout_plan.py#L92)).

One place already does this right: "You all picked"
([liaison.py:70](../../src/themi_home/liaison.py#L70)).

**H6. The model is told there are two people.** Tool choices are `me`, `partner`, `both`
([day_summary.py:303](../../src/themi/standard/day_summary.py#L303),
[travel.py:3008](../../src/themi_google/travel.py#L3008)), and a standing rule says "'We' or 'us' is
both of them" ([tasks.py:3332](../../src/themi/standard/tasks.py#L3332)). The family template's
persona includes "passing notes between partners"
([family.toml:113](../../src/themi_home/templates/family.toml#L113)).

**H7. Some features stop at two adults.** They fail politely, but don't work for three:

- "What could I take off their plate?" asks who, then can't use the answer: the tool takes no
  name ([taking.py:123](../../src/themi/standard/taking.py#L123)).
- Night shifts alternate between exactly two guardians
  ([baby_nights.py:295](../../src/themi_home/baby_nights.py#L295)).
- "My wife", "him" and "in-laws" are understood only when there is one other adult
  ([partner.py:31](../../src/themi/core/partner.py#L31),
  [places.py:559](../../src/themi/standard/places.py#L559)).

### Low

- **H8.** With one other adult, any "she" or "he" is read as the partner, though it may be a child,
  a parent or a friend ([partner.py:16](../../src/themi/core/partner.py#L16)).
- **H9.** Taps on the wall are credited to the first member, because the wall doesn't know who tapped
  ([wall_list_pages.py:145](../../src/themi_home/web/wall_list_pages.py#L145),
  [oven.py:511](../../src/themi_home/oven.py#L511)).
- **H10.** One household has one home, timezone and set of guardians. A child living in two
  homes has no representation. This is a product decision more than a bug.

## 2. Pronouns

What works: people default to "they"; Settings, module pages, setup guides and child messages are
converted. The "she" in the source is a convention, not a bug.

- **P1 (Medium). The converter breaks some sentences.** "Her" becomes "his" or "their" unless
  the next word is on a fixed list ([spoken.py:37](../../src/themi/accounts/spoken.py#L37)). I ran it:
  "Help her get dressed" becomes "Help his get dressed", and "Bring her inside" becomes "Bring
  their inside". No built-in text I found hits this, but lines parents write in the "Ways she can
  help" library go through it ([little_cues.py:182](../../src/themi_home/little_cues.py#L182)).
  Only a daughter's family would never notice.
- **P2 (Medium). Text that skips `spoken()`:** "That link doesn't open her story any more"
  ([milestone_pages.py:168](../../src/themi_home/web/milestone_pages.py#L168)) and the error "not one of
  her medicines" ([baby_wall.py:360](../../src/themi_home/baby_wall.py#L360)), if it's ever shown.
- **P3 (Low). Tool descriptions call every child "she".** A prompt line tells the model to
  ignore that ([pronouns.py:125](../../src/themi/core/pronouns.py#L125)). Neutral descriptions would
  be safer than an instruction to disregard them.
- **P4 (Low). The convention itself.** Writing "she" and converting relies on every author
  remembering, and nothing in `make lint` checks. Writing "they", or placeholders, would fail
  more gently.

## 3. Our own details in the code

- **D1 (High). A relative's real home address** is in a docstring, with whose it is
  ([places.py:5](../../src/themi/standard/places.py#L5)). Tests, evals and prompt notes also hold
  real-looking addresses, clinics, a medicine and Erin's email domain. The repository is private;
  this must be cleaned before it's public, **including the history**, not only the files.
- **D2 (High). Every recipe picture says "MADICEN FAMILY RECIPE"**
  ([recipe_card.py:47](../../src/themi_home/recipe_card.py#L47)). It should use the household's name.
- **D3 (Medium). Our names are in what the model reads.** 32 files under `src/` have Erin, Michael,
  Allie, Hundo, our pets, our car or an employer in live strings, mostly tool descriptions and
  prompt rules; for example [tasks.py:3335](../../src/themi/standard/tasks.py#L3335),
  [liaison.py:721](../../src/themi_home/liaison.py#L721) and
  [little_daycare.py:410](../../src/themi_home/little_daycare.py#L410) ("from Erin to Husband"). They go
  to other people's AI providers, and could surface as people who don't exist in that home.
- **D4 (Medium). Names people see:** the "Who to call" hint, "Erin (555) 010-2231"
  ([baby.py:133](../../src/themi_home/baby.py#L133), [little.py:214](../../src/themi_home/little.py#L214),
  [school.py:82](../../src/themi_home/school.py#L82)), "Good morning, Erin"
  ([weather.py:531](../../src/themi/standard/weather.py#L531)), and "Allie" in the Tween guide
  ([children_tween.md](../../src/themi_home/setup/children_tween.md)).
- **D5 (Low). Comments** cite Michael and bug numbers in many files. Harmless to users.
- **D6 (Medium). Install links point at a private repository** (`ghcr.io/madicen/themi`,
  [install.sh:24](../../deploy/install.sh#L24), and the Safeway guide's download,
  [safeway.md:10](../../src/themi_home/setup/safeway.md#L10)), so nobody else can install or update.

## 4. Telegram

What works: a new Themi starts with the website's chat, answers go back to the surface they came
from, and passkeys or Google sign-in need no Telegram.

- **T1 (High, one-line fix). The persona says "talking with them over Telegram"**, in the family
  template ([family.toml:114](../../src/themi_home/templates/family.toml#L114)) and in the empty one
  ([empty.toml:10](../../src/themi/templates/empty.toml#L10)). Every new install uses the empty one
  with only the web chat, so it's wrong for all of them. It should name the surfaces in use.
- **T2 (High). The family group is Telegram only.** Members count by their Telegram id
  ([outbox.py:1017](../../src/themi/channels/outbox.py#L1017)); in the probe, someone on the web chat
  wasn't counted. Without Telegram, Themi can't ask the family a shared question, and says to make a
  Telegram group ([liaison.py:485](../../src/themi_home/liaison.py#L485)). It also counts
  everyone paired with Telegram as in the group, so a question can wait forever on someone who isn't.
- **T3 (Medium). The command line sets up Telegram only.** `themi init` and `themi invite` print
  only Telegram steps ([setup.py:48](../../src/themi/accounts/setup.py#L48)). The website's
  invites handle both.
- **T4 (Medium). Children's own chat waits on a Telegram decision** (KT3, KT4, KN1 in
  [BUILD_PROMPTS.md](../BUILD_PROMPTS.md)). Deciding "any surface" would unblock them.
- **T5 (Low). The family template has Telegram and not the web chat**
  ([family.toml:9](../../src/themi_home/templates/family.toml#L9)). An older or hand-written setup
  with no bot token has no chat.
- **T6 (Low). Names in the code:** `telegram_message_id` holds every surface's message number, and
  `Member.telegram_user_id` is a core field. Nothing breaks, but it invites new Telegram-only code.

## 5. Country, money and language

- **C1 (High outside the US). Home currency is US dollars**
  ([currency.py:28](../../src/themi/standard/currency.py#L28)), with "$" written directly into budgets,
  receipts and expenses. Other currencies are converted to it.
- **C2 (High for non-English homes). English only.** There's no language setting, and much
  understanding is English patterns, not only the model.
- **C3 (Medium). Airports are ours:** SFO, OAK, SJC, LAX, SEA and HNL have curbs and parking
  lots ([airports.py:32](../../src/themi/connectors/airports.py#L32)). Others work with less detail.
- **C4 (Medium). Services are US ones:** Safeway for filling a grocery cart, UPS and USPS for
  parcel keys, and US food delivery senders
  ([food_orders.py:34](../../src/themi_google/food_orders.py#L34)).
- **C5 (Low). Weather thresholds are in °F, inches and mph**, even with °C chosen
  ([weather.py:79](../../src/themi/standard/weather.py#L79)).
- **C6 (Low). US defaults:** Los Angeles time preselected
  ([claim_pages.py:19](../../src/themi/web/claim_pages.py#L19)), US cups, CDC milestones, school seasons
  by northern months. The crisis line (988) and emergency number (911) can be changed, but setup
  doesn't ask, and those matter most.

## 6. Ways of living

- **W1 (Medium). PDA phrasing is on for every new member**
  ([0002_accounts.sql:20](../../src/themi/storage/schema/0002_accounts.sql#L20)), as are 21:30 to 08:00
  quiet hours and six messages a day. Gentle defaults are defensible, but PDA phrasing was chosen for
  us. Setup could ask.
- **W2 (Low). Device modules follow our appliances** (LG, GE, Roborock, CatGenie, Cozyla). They're
  optional and off until linked, so this limits reach but breaks nothing.

## Why the tests don't catch this

The shared test household is Erin and "Husband"
([family.py](../../tests/fixtures/family.py)). Joining without Telegram has its own scenario, and a
few tests add a grandma, mostly to check she can't see or do a child's things. I found none that asks
who the "partner" is among three adults, whose calendars a third adult sees, or what one adult in
a family household reads. Section 1's behaviour isn't covered.

## Suggested order

1. **Quick fixes:** T1, D2, P2, D4.
2. **Test households first:** one adult; three or more adults, two of them partners; and a
   they/them child whose parents write their own help lines. They would show most of section 1 failing.
3. **Say who's who:** each adult picks a partner or "person to tell" (or nobody), and who sees
   their calendar. This fixes H1 and H2, and most of H6 and H7. Guardians are chosen when a child is added (H3).
4. **One helper for "either / both / any of you"**, by how many adults there are (H5), then tasks
   shared with chosen people (H4).
5. **Neutral examples** in tool descriptions (D3, P3), with a lint check for our names. Run the
   evals after, since the wording steers the model.
6. **The family group on any surface** (T2), and T4.
7. **Before going public:** D1 with the history, and D6.
8. **Only if wanted abroad:** C1, C6, then C2.

## Other languages

The model isn't the obstacle: it reads and writes other languages. The code around it is English.

- **Reading.** About 385 English word patterns in 118 files help choose the tools, read dates and amounts, and check
  that a person asked for what the model is about to do. In another language these mostly refuse:
  a Spanish "tell Ana I'll be late" doesn't match, so the note isn't passed on
  ([liaison.py](../../src/themi_home/liaison.py)).
- **Writing.** Several thousand fixed sentences, plus day and month names, are English in the code.
- **Safety.** The PDA check ([pda.py](../../src/themi/channels/pda.py)) and the unsafe-words list
  ([unsafe_words.py](../../src/themi/unsafe_words.py)) are English patterns. In another language they
  find nothing and say nothing. A language can't be offered until these work in it.

A way that avoids rewriting it all: put each message into English beside the original, let the code's checks read
the English, and have the model answer in the person's language. It costs a model call per message, and names and
quoted words must come from the original. Fixed sentences would move to translation files, one module at a time.

So: other countries in English first (HH12), and a measured trial before promising languages (HH13).

## Decided (Michael, 2026-12-28)

- International is wanted, if it isn't too much of a stretch.
- Three or more adults, polycules and split families are in scope.
- With nobody named, nobody hears about a missed medicine.
- Separated parents have a Themi each, linked for the child. By default they share the child's
  schedule, medicines and allergies, and nothing about either home.

The work is the HH prompts in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

## How this was checked

Text searches, plus a parse of the Python to separate live strings from comments, then reading the
code behind each finding. H1, H2, H3, T2 and P1 were also run. Not covered: the live site in a
browser, how a model behaves with these prompts in another home, and most of the design docs. The
searches would miss an assumption that uses none of the usual words, so this list isn't complete.
