# Templates and Private: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| TP1 | Templates and Private: what each module contacts | Templates and Private | [x] |
| TP2 | Private: the switch, and what it keeps off | Templates and Private | [x] |
| TP3 | Private: AI at home, and a guard on every connection | Templates and Private | [x] |
| TP4 | Private: turning it on and off | Templates and Private | [x] |
| TP5 | Templates: a picker that says who each is for | Templates and Private | [x] |
| TP6 | Templates: Just me, and Gentle start | Templates and Private | [x] |
| TP7 | Templates: New baby, Kitchen, and Kitchen wall | Templates and Private | [x] |
| TP8 | Templates: Housemates | Templates and Private | [x] |
| TP9 | Private: installing it at home, and the guides | Templates and Private | [x] |
| TP10 | Private: backups to a folder | Templates and Private | [x] |
| TP11 | Private: a cookbook without Google | Templates and Private | [x] |

### TP1 · Templates and Private: what each module contacts
Status: [x] (2026-12-28)
Depends on: nothing
Read first: `themi/modules/base.py` (`Module`), `tests/unit/test_module_manifest.py`; every file that imports `httpx`
or a service's SDK.
- A module declares what it contacts outside the home, in words for its page ("Google", "Safeway's website"), or that
  it contacts nothing. Its `kind` doesn't say: `safeway`, `web_recipes`, `flights` and `two_homes` are features.
- Three answers: nothing; always (it's no use without it); and "depends on its address" (`openai_compatible`).
- A module that only does more with an outside one on says nothing itself. One with a part that goes outside
  (`account_migration`'s pairing) names that part, so Private can stop it and keep the rest.
- The core's own outside calls are listed the same way: backups, pairing with another Themi, and any others found.
- A module's page says it, under what it costs.
Energy: none.
Tests: a module that declares nothing fails, as with `ownership`; a file that opens an outside connection belongs to a
module or core part that says so.

Notes: `Module.outside` on every module (`Outside(who, when, what)`, `STAYS_HOME`), shown on its page; what the core contacts by itself is `CORE` in `outside.py`.
- A test fails a module that declares nothing, and a file that connects without a declaration.

### TP2 · Private: the switch, and what it keeps off
Status: [x] (2026-12-28)
Depends on: TP1
Read first: `themi/config.py` (`CORE_KEYS`, `resolve_modules`, `resolve_start`), `themi/modules/{planning,portal,report}.py`.
- `private = true` under `[core]` in `themi.toml`, and in the Modules page's draft, so it's applied by a restart and can
  be undone like any other change. The page that turns it on is TP4.
- At start, a module that always goes outside is left off with what requires it, with "Private is on" as the reason,
  whether the template or the file named it. Themi still starts.
- The planner knows it: turning on such a module, or a group with one in it, says Private keeps it off.
- `themi config show` says Private is on and what it's keeping off.
Energy: none.
Tests: the family template with Private on starts, with no module on that always goes outside; a module added by hand
stays off with its reason; a draft with both; Private off changes no golden file.

Notes: `private = true` under `[core]` in themi.toml. The planner's `desired()` is what they chose, `held()` what Private keeps off, so turning it off finds everything as it was.
- Which modules go is worked out from `outside`, not from a list.

### TP3 · Private: AI at home, and a guard on every connection
Status: [x] (2026-12-28)
Depends on: TP2
Read first: `themi/ai/{settings,router}.py`, `themi/ai/adapters/openai_compat.py`, `themi/http.py`,
`themi/web/site.py` (the content security policy).
- With Private on, only an AI server at home answers, for everyone. My AI refuses another address with the reason; keys
  already saved are kept and not used, and no fallback goes to them. The address is checked on each connection, not
  only when saved, since a name can come to point elsewhere.
- Voice notes and pictures go only to a home model that can take them; otherwise Themi says it can't here.
- A guard under everything, for what a declaration missed: with Private on, the process refuses a connection or a name
  lookup that isn't to home, and logs which part asked (never what it was sending). Suggested:
  `sys.addaudithook` on `socket.connect` and `socket.getaddrinfo`. Check that it sees asyncio's connections and every
  SDK in use, and write in Notes what it can't see.
- A backup or a pairing to an outside address doesn't run, and says why.
- Themi's pages load nothing from outside: the policy drops Google's and Telegram's addresses.
Energy: none.
Tests: a home address, a public one, and a name that changes from one to the other; a fallback that would have gone to
Gemini; a module that breaks its word is stopped by the guard; the policy with Private on and off.
Needs: a computer running Ollama, for one real try. Which model did what goes in Notes.

Notes: `Home` says whether an address is at home, and `guard` (a Python audit hook) refuses any other connection or name lookup.
- The guard can't see a library that connects from its own C code (`curl_cffi`, CatGenie's), nor what a server at home passes on.
- **Not tried with a real Ollama**: there's none on the computer this was written on. Its tests use fakes.

### TP4 · Private: turning it on and off
Status: [x] (2026-12-28)
Depends on: TP3
Read first: `themi/web/modules_page.py`, `template_confirm.html`, `themi/web/welcome.py`, `themi/channels/outbox.py`.
- Its own row on the Modules page, for an admin who has signed in recently. Before anything changes, a page says what
  goes off, by group, with what each contacts, and what comes on: the website's chat and `openai_compatible`.
- It can't be turned on while it would shut someone out or leave Themi unable to answer: the admin needs a passkey, and
  a home AI server that answers a test. Members who use only Telegram or Slack are named, with how each can join the
  website first; the admin may go on without them.
- It says plainly that the website's chat has no notifications yet, so a reminder waits until someone has the page or
  the wall open. Medicine reminders are named on their own line when anyone has them. (TP13 may change this.)
- What was waiting to go out by Telegram moves to the website's chat. Nothing is dropped or sent twice.
- It says when the website itself can be reached from outside (`public_url`): Private doesn't change that.
- Turning it off says what may go outside again, and turns nothing on by itself.
- Browse and each kept-off module's page show "Private keeps this off", with what it contacts.
Energy: none: which modules are on says nothing about anyone.
Tests: a household on Telegram turning it on, with one member not on the website; no AI server; a medicine reminder
due across the restart; turning it off again finds the linked accounts still there.

Notes: `/modules/private`. Going on needs a passkey or a recovery code, and a home AI that answers a test.
- Reminders are weaker with Private on: nothing rings on a phone. The page says so, with medicine on its own line (TP13).

### TP5 · Templates: a picker that says who each is for
Status: [x] (2026-12-28)
Depends on: TP4
Read first: `themi/config.py` (`Template`, `load_template`), `modules.html`, `themi/web/welcome.py`; "CR11" and "CR12"
(`python tools/prompts.py show`).
- A template file gains a title, one sentence on who it's for, and its place in the list. What it needs (a Google
  account, a bot token) is worked out from its modules, not written by hand.
- The picker is cards instead of a list of names. The welcome page's "Choose what Themi is for" opens it.
- Private is a card of its own there, ticked along with a template ("Just me", with Private). Each card then shows
  what that template loses with Private on, so the choice is made once and seen whole.
- A template that would be little use with Private on says so. None is hidden.
- `family`, `work` and `empty` get their words. Every installed template is checked: known modules, everything they
  require, an AI provider, a way to chat, roles and a persona.
Energy: none.
Tests: a new Themi goes from claim to a chosen template with Private on; a template with a missing requirement fails;
switching between templates keeps what the confirm page shows today.

Notes: `/modules/templates`, from the Modules page and the welcome steps. Template files gained `title`, `who`, `order`, `words`, `wording` and `swaps`; `template_problems()` checks each installed one.
- A card says a template would be of little use when Private keeps off more than 40% of its own modules.

### TP6 · Templates: Just me, and Gentle start
Status: [x] (2026-12-28)
Depends on: TP5
Read first: `themi_home/templates/family.toml`, `themi/templates/work.toml`; HH2's test households.
- **Just me**: one adult at home. The family's everyday modules without the ones that need a second person (`liaison`,
  `chore_chart`, `taking`), the children's, or the devices, which are added when someone has them.
- **Gentle start**: for someone overwhelmed, or with ADHD or a PDA profile. Few modules: `tasks`, `routines`,
  `reminders`, `focus`, `breaks`, `burnout`, `day_summary`, `body_double`, `guided_steps`, `memory`, with a chat and an
  AI. Its card describes what it does, never a diagnosis someone must have.
- Both start with the website's chat. Each has its own persona, and rewords only the tools and rules that assume a
  partner or a family, as `work` does. Nothing says "your family" to someone who lives alone.
- Burnout asks who gets what can't wait: with one adult, it must work with nobody chosen, or with someone outside.
- Both are useful with Private on: check each that way too.
Energy: none new: the modules keep their inputs and switches.
Tests: each template's golden tool list; a day in each on fakes, with and without Private; the eval cases that apply to
a home of one.

Notes: `just_me.toml`, `gentle_start.toml`, with `alone.words.toml`: phrases said another way in all the model reads. Fixed text goes through `at_home`.
- **The evals weren't run** (they need a real model). Each template's tools are in `tests/golden/templates.json`.

### TP7 · Templates: New baby, Kitchen, and Kitchen wall
Status: [x] (2026-12-28)
Depends on: TP5
Read first: the Children Master Plan's "Rules every children's plan keeps"; `themi_home/{children,baby,recipes,wall}.py`
(`requires` and `optional`); the guides in `themi_home/setup/`.
- **New baby**: expecting, or the first year. `children`, `children_baby`, `children_milestones`, `groceries`, `pantry`,
  `meals`, `leftovers`, `tasks`, `reminders`, `burnout`, `breaks`. It works before there's a child to add, and for one
  parent as well as two.
- **Kitchen**: food only. `recipes`, `recipe_groceries`, `recipe_ideas`, `web_recipes`, `cooking`, `cooking_timers`,
  `gram_weights`, `pantry`, `groceries`, `meals`, `leftovers`, and what those require.
- **Kitchen wall**: a shared screen first. `wall`, `calendar`, `chore_chart`, `routines`, `lists`, `groceries`,
  `weather`, and what those require. Its welcome steps include putting the wall on a screen.
- The cards are honest about needs: Kitchen's cookbook is a Google Doc until TP11, and Kitchen wall's calendar is
  Google's until TP12, so with Private on it has no calendar.
Energy: none new, as TP6.
Tests: as TP6, for each; New baby with no child yet, then one added; the wall with no calendar isn't broken or empty.

Notes: `new_baby.toml`, `kitchen.toml`, `kitchen_wall.toml`. The wall adds an optional welcome step, "Put the wall on a screen".
- Kitchen wall has no calendar with Private on until TP12.

### TP8 · Templates: Housemates
Status: [x] (2026-12-28)
Depends on: TP5, HH10
Read first: `docs/prompts/any-household.md` (HH3 to HH10, done) and the audit, section 1.
- Adults who share a home and aren't a couple: `tasks`, `chore_chart`, `taking`, `lists`, `groceries`, `buying`,
  `maintenance`, `reminders`, `calendar` and `liaison` if its notes read well between housemates.
- Private to each by default: nobody sees another's calendar, tasks or mail until they share it (HH4, HH6).
- A chore undone is never told to the others as someone's fault, and no one is made the house's manager by the wording.
- "The household" or "the house", never "the family" or "your partner". `words` on the site covers "Family" already:
  find what it doesn't.
Energy: nobody's energy is hinted at to a housemate, not even as "having a hard day"; test it.
Tests: HH2's household of three adults with no partners, a week on fakes: what each can see of the others; no message
or page says partner or family.

Notes: `housemates.toml`, `housemates.words.toml`.
- Found on the way and fixed for everyone: the tracking setting assumed a partner; an overdue nudge in a home of three or more named the same person each time, and now offers "someone here"; tier labels and `/familygroup` said family.
- "Your people" and the calendar's "My partners" still say partner: it's where two housemates who are a couple say so.

### TP9 · Private: installing it at home, and the guides
Status: [x] (2026-12-28)
Depends on: TP4
Read first: `deploy/install.sh` ("publish"), `docs/{INSTALL,DEPLOY,SERVICES,ENVIRONMENT,FEATURES}.md`, `passkey_pages.py`.
- The installer calls Tailscale Funnel "a private https:// address", but Funnel puts the website on the public
  internet, behind its sign-in. Say that, whoever is installing.
- A third choice: `tailscale serve`, reached only by the household's own devices. It still gives HTTPS, which passkeys
  need. Say what Tailscale itself learns: the devices, and the machine's name in the public certificate records.
- With no Tailscale at all: what works on the home network without HTTPS, checked for passkeys and the microphone, and
  a way to sign in without them. If that needs more than a guide, it's a prompt of its own.
- What the host still does: pulling releases, and checking for new ones. With Private, checking is asked first, and
  updating by hand is written down.
- A guide, "A Themi that stays at home": the computer it needs for a model, setting up Ollama, Private, backups, and a
  plain list of what still goes outside.
Energy: none.
Tests: the installer's choices, as its other steps are tested; `make lint` for the docs.

Notes: The installer asks who can reach the website: the internet (Funnel), your own devices (`tailscale serve`), the home network (`THEMI_BIND=0.0.0.0`), or this computer. `THEMI_PUBLISH` answers it; `THEMI_FUNNEL` still works.
- The home network never worked before: compose only listened on the computer itself, though the installer said otherwise.
- Without HTTPS there are no passkeys and no microphone (its buttons hide themselves). Signing in: a recovery code, now offered when signed out even with no passkey, or `themi login-link`. No prompt of its own was needed.
- With Private on, Themi leaves `control/private` for the host's runner, which then asks GitHub only when Update is pressed, and restarts without a download. **On a Themi already installed, copy the new `control.sh` and `update.sh` across** for that.
- The guide is `docs/PRIVATE.md`. Its Ollama steps weren't tried here.

### TP10 · Private: backups to a folder
Status: [x] (2026-12-28)
Depends on: TP3
Read first: `themi/backup/{s3,snapshots,job}.py`, `docs/ENVIRONMENT.md` (backups).
- Backups go to S3-compatible storage only. Add a folder: a USB drive or a network share, mounted into the container.
  The same encrypted snapshots, pruning, `themi backup --list` and `themi restore`. S3 storage at home works already.
- Useful to anyone, with Private or not. Both places at once is allowed.
- A drive that isn't plugged in is noticed: never write into the empty mount point, and tell an admin when a backup is
  overdue. A folder on Themi's own disk is allowed, with a warning that it's lost with the disk.
Energy: none.
Tests: backup, prune and restore from a folder; a missing drive; a full one leaves no half-written snapshot.

Notes: `THEMI_BACKUP_DIR`, alone or beside storage: each place is a job of its own, with its own last success and warning. `docs/DEPLOY.md` section 7 has the mounting.
- A folder is written to only when it holds `.themi-backups`, which `themi backup --use-folder` leaves once. That's how a drive that's out is told from an empty folder.
- `restore latest` takes the newest from either place. After plugging a drive back in, restart Themi's container.

### TP11 · Private: a cookbook without Google
Status: [x] (2026-12-28)
Depends on: nothing
Read first: `themi_home/{recipes,cookbook_save,cookbook_edit,web_recipes}.py`, `web/recipe_books.py`; the RC and CF tracks.
- The cookbook is a Google Doc, read every 15 minutes, and changes are written back to it. Add one Themi keeps itself:
  recipes typed or pasted on the Recipes page, or read from a picture by a model that can, checked before saving.
- `cookbook_save` and the changes left while cooking go to whichever cookbook the household has.
- One home for each recipe. A household with a Doc keeps it and sees no change; copying a Doc's recipes into Themi's own
  cookbook is offered, once.
- Export the whole cookbook as a file.
- If the recipe pages need a new look for this, stop for a mock first.
Energy: none.
Tests: add, edit, cook and undo with no Google; the family's cookbook tests unchanged; the copy leaves the Doc alone.

Notes: `cookbook_own.py`; pages `/recipes/add`, `/recipes/type`, `/recipes/<id>/edit`, `/recipes/export`, in the site's usual forms, so no mock was needed.
- Themi's recipes are rows like the Doc's, with keys that start `own:`, so finding, cooking, groceries and notes needed no change. A household with no Google has this cookbook without choosing it.
- Copying a Doc is a fold on its Accounts page, or a banner on Recipes while Google is off. Every book comes across and none is read again. Choosing the same Doc later gives unchanged recipes back to it.
- With Private on, a picture is read on the Recipes page only: `recipe_from_picture` is part of `web_recipes`, which stays off.
- Not there yet: more than one book without Google, and putting an exported file back in one go.
