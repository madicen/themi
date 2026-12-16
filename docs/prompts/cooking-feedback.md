# Cooking feedback: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| CF1 | Cooking feedback: step links for ingredient groups and collective words | Cooking feedback | [x] 2026-11-27 |
| CF2 | Cooking feedback: notes while cooking | Cooking feedback | [x] 2026-11-27 |
| CF3 | Cooking feedback: sorting notes, Themi's own fixes, bug reports | Cooking feedback | [x] 2026-11-27 |
| CF4 | Cooking feedback: recipe edits written to the doc | Cooking feedback | [x] 2026-11-27 |
| CF5 | Cooking feedback: the wrap-up review | Cooking feedback | [x] 2026-11-27 |
| CF6 | Cooking feedback: the recipe page, and "From last time" | Cooking feedback | [x] 2026-11-27 |
| CF7 | Cooking feedback: Themi-side fixes for prep jobs and timer chips | Cooking feedback | [x] 2026-11-27 |
| CF8 | Cooking feedback: Themi-side fixes for sentence splits | Cooking feedback | [x] 2026-11-27 |
| CF9 | Cooking feedback: notes from the recipe page | Cooking feedback | [x] 2026-11-27 |

Design source: the [Themi Cooking Feedback Plan](https://claude.ai/artifact/HqDg5tQhrasA4p3NcRKkrV).
Read it with the Claude Docs tools, like the other plans. Michael asked on 2026-11-27 for a
way to give feedback while cooking that can change the recipes: some of it is Themi's bugs
(a step's amounts missing the lines the recipe calls "spices" together), some is the recipe
itself (a step that is really two). Decisions the same day: a recipe change goes into the
Google Doc on approval; notes are captured while cooking and reviewed after [All done], with
anything undecided waiting on the recipe's page; Themi's own display mistakes are fixed on
its side and also filed as bug reports. Answered in the doc the same day: a display fix
needs no approval, so it applies as soon as the note is sorted, before wrap-up (anything
needing approval, or a fix not ready before the session ends, waits for wrap-up); and only
the person whose session it was approves a recipe change, even for the shared cookbook.
Prep-job and timer fixes (CF7), sentence-split fixes (CF8) and notes from the recipe page
(CF9) were added to the plan. The prefix is CF.
Rules every CF prompt keeps:

- Notes, recipes and steps are data in delimited blocks for the model; recipe text is quoted
  as written. A proposed recipe op quotes its old words exactly and is dropped if they aren't
  in the recipe.
- Every doc write is staged through `themi.autonomy.stage` (`cookbook_edit`); every line to a
  person goes through the outbox; model calls through the router; time from `themi.clock`.
- PDA: nothing is asked while cooking ("Noted for after." and nothing more); offers have
  buttons and [Not now]; nothing said in chat about notes waiting or a half-done session.
- No energy in notes, proposals or reports. Tests use the fake Docs client and the scripted
  provider; no real network.

### CF1 · Cooking feedback: step links for ingredient groups and collective words
Status: [x] 2026-11-27
Depends on: CK2
Read first: the plan's "The spices bug"; CK2's notes; `themi_home/cooking_links.py`
(`rule_links`, `gaps`, `StepLinks.links`, `ensure`); `themi_home/cookbook.py`
(`_ingredient_groups`, how `Line.group` is set).
A bug fix: start with failing tests.
- Group names by rule: a step whose words name an ingredient group ("the masala paste", "the
  spice mix", "spices" for a "Spices" group) uses every line of that group, matched with
  `name_key` and `stem` as items are.
- `gaps` also returns a step the rule found something for when it has a collective word:
  "spices", "seasonings", "dry ingredients", "wet ingredients", "the rest", "everything
  else", "remaining", or a group's name. `AMOUNT_WORDS` stays as it is.
- For a gap step, `links` joins the model's lines to the rule's (sorted, no repeats) instead
  of using them only when the rule's list is empty. Each model link is still checked with
  `in_line`. `ensure` asks when any gap has no cached answer, as now.
Tests (unit, `test_cooking_links.py`): "Add the onion and spices" with four lines under a
"Spices" group links onion plus all four; the same with ungrouped spices joins the scripted
model's lines; "the baking powder" still doesn't take "onion powder"; a cached answer is
reused without a call; with no model, rule links only. Integration: the cook screen's
amounts for that step list all five lines.
Scenario: cooking a recipe whose step 2 says "add the onion and spices", the step shows the
onion and the cumin, paprika, chili and salt lines.

Notes:
- `cooking_links.group_words` and `COLLECTIVE`. A group's name is matched with a final "e"
  dropped from each stemmed word ("spice" and "spices" stem differently); "for", "the",
  "and", "with" are left out of group names ("For the sauce" is "sauce").
- Deviation: a step whose group name the rule already linked isn't a gap for that reason
  alone (the rule found its lines); only `COLLECTIVE` words and the old amount rule make gaps.
- Pancakes' step 3 ("the dry ingredients ... the wet ingredients") is now a gap, so cooking it
  asks once more. Tests that start pancakes on the screen queue that answer:
  `PANCAKE_LINKS` in `test_cook_screen.py` and `test_oven_timers.py`, and a second
  `{"steps": []}` in `test_recipe_pages.py`. `test_every_rule_link_is_named_in_its_step`
  now also allows a link whose group the step names (Biryani's "masala paste").
- Michael asked (2026-11-27) to build CF1 to CF9 in one go with one full run at the end, so
  `make test-all` for CF1 is part of CF9's.

### CF2 · Cooking feedback: notes while cooking
Status: [x] 2026-11-27
Depends on: CK1, CK8, CK12
Read first: the plan's "What the family sees" (leaving a note) and "Data model";
`themi_home/cooking_screen.py` (`state`, `act`), `web/session_pages.py` (the cook act
route), `templates/cook/_step.html`, `_amounts.html`, `static/cook.js`, `cooking_voice.py`;
`Cooking.on_text`.
- Migration `cooking_schema/0006_notes.sql`: `cooking_notes` with every column the plan
  lists, including the sort's columns (filled from CF3), and `recipe_fixes` and
  `cookbook_edits` (used from CF3 and CF4), so the track takes one migration.
- `themi_home/cooking_notes.py`: `CookingNotes.add(session, member, *, chip, said, line,
  how)` saves the note against the session's current part (label, index, its words as
  shown, the recipe's digest). An empty note (no chip, no words) is refused.
- The cook screen: a [Note] button under the step (64 px), opening a sheet with the chips
  "Missing ingredients", "Split this step", "Wrong amount", "Something else", a text box and,
  where push-to-talk is on, the mic. A chip alone saves. A [Note] on each line of the amounts
  drawer saves with that line. New act actions `note` and `line_note`, CSRF-checked, the old
  `seq` rule as for the other moves (a note isn't lost to a stale `seq`: it's saved against
  the part shown when the sheet opened, sent with the request). "Noted for after." shows
  for 4 s on the screen. `state` gains `notes`: the count left this session.
- Chat and voice while a session is going on: "note: ...", "note that ...", "next time ...",
  "Themi, note ..." save a note (how typed or voice) and reply "Noted for after." Free
  phrasing through a `cooking_note` tool in the cooking group.
- Either partner on a group session; each note keeps who left it.
Tests: unit for `add` (current part, line, refused empty), the act route (owner, partner,
stale `seq`, CSRF), the chat prefixes and the tool; browser test: a chip tap saves and the
line shows; no question is ever sent.
Scenario: Michael taps [Note] then "Split this step" on step 3, says "note: less salt next
time" in chat, and both notes are saved on the right steps with nothing asked.

Notes:
- `themi_home/cooking_notes.py` (`CookingNotes`, installed by the cooking module and kept
  as `Cooking.notes`); `cooking_schema/0006_notes.sql` holds every CF table and the
  `cookbook_edit` action category. A note's `shown` keeps what the screen showed (the step's
  amounts, the noted line's words) for the sort and the report.
- The screen: `cook/_note.html` under the step (a `<details>` sheet, closed by `cook.js`
  once a note is sent); the drawer's lines get "Not used here" and "Wrong amount". The
  chips are `.cook-note-chips`, not `.cook-offers` (the timer chips' box, which scripts
  and tests look for). `state["notes"]`: on, count, chips, line chips.
- `note` and `line_note` are handled before the `seq` check; the label sent with the tap
  places the note.
- Chat: `CookingNotes.on_text` sits just ahead of `Cooking.on_text`; voice goes to
  `on_said` first in `cooking_voice.say` (how "voice", the screen's line). The
  `cooking_note` tool is in the recipes group; golden `tools.json` and `handlers.json`
  change for it as they should.

### CF3 · Cooking feedback: sorting notes, Themi's own fixes, bug reports
Status: [x] 2026-11-27
Depends on: CF1, CF2, F1
Read first: the plan's "Kinds of note", "Sorting", "Step links with fixes" and "Bug
reports"; `standard/feedback.py` (`FeedbackBook.record`, the report format); CK2's
`StepLinks`; GW5 (gram corrections).
- `CookingNotes.sort(note)`: one structured call through the router (`AITask.RECIPES`,
  background kind), started as a job when a note is saved. Recipe, step as shown with its
  amounts, and the note each in its own data block. The answer: kind (`display`, `change`,
  `note`, `other`), a one-line summary, and per kind: link changes, recipe ops, note text, or
  a bug summary. Validation: link changes kept only when `in_line` passes; each recipe op
  only when its old text is the recipe's (an unmatched one turns the note into `note` kind);
  op names from the closed set. With no model or a failed call: kind `note` with the note's
  words, and a bug report.
- Display fixes (V1: links only) go into `recipe_fixes` with the step's hash and apply at
  once: `StepLinks.links` applies a recipe's live fixes last (added and removed lines); a fix
  whose step hash doesn't match the step is ignored. The cook screen redraws (`drawn`
  changes), with the line "Added the spices to this step." from the fix's summary.
- Bug reports: `display` and `other` notes, and any note the sort couldn't do, are recorded
  in the feedback book as `bug` (or `idea` when the sort says so) with the cooking snapshot
  (recipe name, key, book; step label and words; amounts shown; the note; kind and fix;
  session id; links digest). Text starts "Cooking:". `bug_id` on the note.
- A wrong gram weight goes to GW5's correction instead of a fix.
Tests: unit for each kind with scripted answers, the validation drops, the no-model road,
a fix retired when the step's words change, the report's snapshot (no energy, no chat
history); integration: a note on a step redraws its amounts.
Scenario: "the spices aren't here" on a step CF1 still can't link (no group, the model left
them out) adds them within the session, and `themi feedback` shows the "Cooking:" report.

Notes:
- `CookingNotes.sort` (job `cooking.note_sort`, enqueued when a note is saved; scenarios run
  it right after the message that saved it, so queue the sort's answer before the note).
  `settle` checks the answer: `SORT_SCHEMA` asks for every field, empty where it doesn't
  apply. A failed call keeps the note as a note (an `add_note` op) and files a bug.
- Recipe ops live in `themi_home/cookbook_edit.py` (`Op`, `apply`, `inverse`, `Rejected`),
  anchored on the recipe's words. Added `remove_step` and `remove_note` (not in the plan's
  list) so every op has an inverse for undo. A recipe note is an `add_note` op whose text
  is "Note: <words> (cooked Oct 21)", which the cookbook parser reads as a note.
- Statuses after a sort: `open` (a change, a note, or a grams fix to decide), `fixed` (a
  link fix applied), `reported` (other). `recipe_fixes` rows are read with
  `cooking_notes.live_fixes`; `StepLinks.links` applies them last.
- A wrong gram weight comes back as a display note with `grams`, status `open`: the
  weights guide is a doc, so CF5 offers [Fix the weights guide] at wrap-up and calls GW5's
  `GramWeights.check` and `correct` then.
- `/session/state` doesn't ask for step links (the view and act routes do).

### CF4 · Cooking feedback: recipe edits written to the doc
Status: [x] 2026-11-27
Depends on: CF3, RC5
Read first: the plan's "Recipe ops" and "The doc write"; `themi_home/cookbook.py`
(`entry_range`, `entry_requests`, `delete_requests`), `cookbook_save.py` (`_write`, the
revision check, staging), `recipes.py` (`sync`, `store_doc`); `tests/fakes/gdocs_api.py`.
- The ops: `replace_step`, `split_step`, `merge_steps`, `insert_step`, `replace_line`,
  `insert_line`, `remove_line`, `add_note`, as dataclasses with `apply(recipe)` (for web
  recipes and previews) and `requests(document, entry)` (for the doc), plus `inverse()` for
  undo.
- `cookbook.py` builds the requests: each op's paragraph found by exact text inside the
  entry's range only; words replaced inside a paragraph so its style is kept; new steps copy
  the neighbour's style; hand-numbered entries numbered alike with later steps renumbered in
  the same batch; `add_note` into "Recipe Notes:" or a new paragraph before "Source:" and
  `-----`, as "Cooking note (Nov 27): ...".
- A `cookbook_edit` action, default tier ask, in the recipes trust group: payload is the note
  id, recipe id, book and ops. Execute: read the doc, build the requests, one
  `batchUpdate` with the revision read; old text not found → nothing written, note `stale`,
  sorted once more. Then `Recipes.sync(force=True, which=book)` and a `cookbook_edits` row
  (revisions before and after). A web recipe's ops apply to its `recipes` row instead.
- `undo(edit_id)` stages the inverse ops, written only while the doc still has the words
  Themi wrote.
Tests: unit for every op on a fake doc (plain and hand-numbered entries, a grouped
ingredient, the Biryani-like entry with "Ingredients" twice), the paragraph search scoped to
the entry, stale old text, the revision retry, undo and undo refused; integration: approval
through the tiers writes, re-syncs, and the cook screen shows the new steps.
Scenario: approving "split step 3 into two" makes the doc's step 3 two numbered steps, and
the next cook of the recipe shows 3 and 4 where 3 was.

Notes:
- `themi_home/cookbook_edit.py`: `read_entry` reads an entry's paragraphs with their roles
  as the parser does (a second "Ingredients" over the steps counts as Instructions, as for
  Biryani); `edit_paras` makes the ops on them, renumbering a hand-numbered entry's steps
  in its own style ("3\\. "); `requests_for` turns that into deletes and inserts, last
  position first, every new paragraph set to NORMAL_TEXT. A changed paragraph is replaced
  whole, so inline formatting inside it (bold words) isn't kept: the fake Docs API only
  takes whole paragraphs, and steps are plain text in the family's doc.
- `CookbookEdits` (installed by `CookingNotes`, as `notes.edits`): `stage` (the tap is the
  yes: `requested=True`; at a tier that still asks, the card goes to chat and the note is
  `staged`), `stage_undo`, the `cookbook.edit` executor. A web recipe's ops go to its
  `recipes` row, said as "Themi's copy". The doc search uses `entry_range` by key, so the
  twin "Chocolate Peanut Butter Bars" entries stay apart.
- An op whose old words aren't in the doc: nothing written, the note `stale` and sorted
  once more (`MAX_SORTS` 2). Undo is refused the same way once the words Themi wrote
  changed.
- The scenario's "next cook shows 3 and 4" is covered by `test_a_split_step_goes_into_the_doc`
  (Themi's copy read again) and CF5's scenario.

### CF5 · Cooking feedback: the wrap-up review
Status: [x] 2026-11-27
Depends on: CF4, CK6
Read first: the plan's "After [All done]"; `themi_home/cooking_wrap.py` (`offer`, `tap`,
`WRAP_TAPS`); `templates/cook/` wrap partials; the chat card's wrap-up buttons.
- `cooking_wrap.offer` gains the notes, after the warm line and before RC5's save and the
  other CK6 offers, one at a time: the note (who left it on a group session), the proposal
  as before and after with the changed words marked (a split shows the new steps listed),
  and [Change the recipe] [Keep as a note] [Not now]. A display fix already applied shows
  "Fixed on Themi's side, and reported" with [OK] [Undo]. An `other` note isn't offered.
- [Change the recipe] stages `cookbook_edit` and the tap approves it at tier ask; on a
  group session only the session's owner's tap approves (the partner sees the offer but
  not the approving buttons); the line
  after says "Changed in the cookbook" (or, at a higher tier, what the tier says). [Keep as a
  note] stages an `add_note` op. [Not now] sets the note `waiting`. A note still being
  sorted when its turn comes is skipped and waits.
- The same offers on the chat card where the wrap-up shows there. Nothing in chat if they
  leave the screen.
Tests: the order of offers, each button's effect, a group session's attribution, the
still-sorting skip, no message when the screen is left; browser test: before and after
shown, a tap moves to the next offer.
Scenario: after [All done], Erin sees the split, taps [Change the recipe], keeps "less salt"
as a note, and then gets CK6's "Anything used up?"

Notes:
- `themi_home/cooking_notes_wrap.py`: `offer` (first in `cooking_wrap.offer`), `describe`,
  `preview` (before and after, `marked` words new in the after), `tap`, `decide` (shared
  with CF6's page), `fix_grams` (GW5's `check` then `correct`; a weight that looks off is
  left waiting for chat). `cook/_wrap_note.html` on the screen; `state["wrap"]["can_decide"]`.
- The change offer reads "Make this change to the recipe?" (not "From your note."): the
  same words show on the recipe's page, where others read them too.
- Cooked in chat with no screen open, `finish` sends the first note's offer as a message
  with buttons (`cooking_note` button kind); each answer edits it and sends the next. A note
  sorted after that began is offered when it's the only one left (`offer_late`).
- A partner can't see an ended group session's screen (CK1's `recent_ended` is the owner's),
  so the partner case is tested as a refused tap.

### CF6 · Cooking feedback: the recipe page, and "From last time"
Status: [x] 2026-11-27
Depends on: CF5, RC6
Read first: the plan's "Later"; `web/recipe_pages.py` (`recipe_page`),
`templates/recipe.html`; `cooking_screen.state`.
- The recipe page gains "Notes from cooking": waiting notes with the CF5 buttons (CSRF
  forms), and the changes made from notes, newest first, each with [Undo] while the doc has
  Themi's words (CF4's `undo`).
- The next cook of that recipe: a waiting note shows on its step (matched by the step's
  words, else its index) as "From last time: <note>", small, with nothing to answer. A
  stale or decided note doesn't show.
Tests: the page's lists and buttons (family only), undo from the page; the step's line on
the next session, gone once decided.
Scenario: a note left at [Not now] shows on the recipe page and on its step the next time
the recipe is cooked; deciding it on the page clears both.

Notes:
- "Notes from cooking" on `recipe.html` (`page_notes`, `page_history` in
  `cooking_notes_wrap.py`), `POST /recipes/{id}/notes/{note}` and
  `POST /recipes/{id}/changes/{edit}/undo`. Waiting, open, fixed and stale notes show; a
  stale one is offered only as a note. [Undo] shows while Themi's copy still has the words;
  the doc is checked again when it's tapped.
- `state["last_time"]` on the step: matched by the step's words while the recipe has them,
  else by its place. Tests are in `tests/unit/test_recipe_page_notes.py`.

### CF7 · Cooking feedback: Themi-side fixes for prep jobs and timer chips
Status: [x] 2026-11-27
Depends on: CF3
Read first: the plan's "More Themi-side fixes (CF7, CF8)"; RC3a's prep jobs
(`Cooking.prep_jobs`, `with_amount`), RC3c's timer offers and `cooking_timers.py`; CF3's
`recipe_fixes` and sort schema.
- The sort's schema gains `prep` (the job as shown, the job to show or none) and `timer`
  (the chip as shown, the chip to show: label and minutes, or none) fixes, validated against
  what the step actually showed.
- Each kept in `recipe_fixes` (kinds `prep`, `timer`) with the step's hash, applied at once
  as link fixes are, retired by a step-hash change, and filed as a bug report too.
- `prep_jobs` and the step's timer offers apply a recipe's live fixes last; the screen and
  the chat card redraw.
Tests: each fix applied, removed, retired by a changed step; validation drops a fix for a
job or chip the step didn't show; the report.
Scenario: "that timer should be 12 minutes" on step 4 changes the chip to 12 min at once,
and the next cook shows 12 min too.

Notes:
- Prep jobs belong to the recipe, not a step, so a prep fix is a `recipe_fixes` row with
  step index -1, matched by the job's words (`prep_fixes`, `apply_prep`); `Cooking.prep_jobs`
  applies them to every new session, and the session the note came from is fixed at once.
- Timer fixes (`timer_fixed`) go through `cooking_timers.step_durations`, used by the cook
  screen's chips and the chat card's buttons. OV7's proof offer still reads the step's own
  words.
- `undo_fix` undoes every fix the note made (by `note_id`).

### CF8 · Cooking feedback: Themi-side fixes for RC3b's sentence splits
Status: [x] 2026-11-27
Depends on: CF3, RC3b
Read first: the plan's "More Themi-side fixes (CF7, CF8)"; `cooking.step_parts`,
`LONG_STEP`, `SENTENCE`.
- A `split` fix: for one step, the sentence numbers to split after, used instead of RC3b's
  own choice for that step (an empty list keeps it whole). Only for a note about how Themi
  split a long step on screen; a note asking for a split of the recipe itself stays a
  recipe change (CF4).
- `step_parts` takes the recipe's live split fixes. A session that's going on keeps the
  part it's on: the screen moves to the part holding the same first sentence.
Tests: a fix splits where it says, keeps a step whole, is retired by a changed step; a
session mid-step lands on the right part; the sort tells a display split from a recipe split
(scripted).
Scenario: Peasant Bread's long step 3, split mid-thought, is split at the right sentence
after one note, while still on it.

Notes:
- A recipe carries its split fixes as `Recipe.splits`, added when it's read through
  `Recipes.loaders` (`CookingNotes.with_splits`), so the 16 `step_parts` callers needed no
  database handle. `step_parts` uses them instead of the 400-character rule for that step.
- The sort is told the whole step's sentences, numbered; `split.whole` keeps it as one.
- The session on that step moves to the part holding the same first sentence.

### CF9 · Cooking feedback: notes from the recipe page
Status: [x] 2026-11-27
Depends on: CF3, CF6
Read first: the plan's "Notes from the recipe page (CF9)"; CF2's note sheet; CF6's recipe
page.
- Each step and ingredient line on the recipe's page gets the same [Note] sheet and chips,
  with no cooking session (CSRF forms, family only).
- Saved with `session_id` null and how "page", sorted the same way. A display fix applies at
  once; a recipe change or note is offered right there with [Change the recipe] [Keep as a
  note] [Not now], approved by whoever left it.
Tests: a page note saved and sorted, each offer's buttons, the display fix on the next cook.
Scenario: Erin notes "this is two steps" on the recipe page, approves the split there, and
the doc changes.

Notes:
- `CookingNotes.add_on_page` and `POST /recipes/{id}/note`; a [Note] sheet (chips and words)
  on each step and line of the recipe's page. The note is sorted during the request, so its
  offer (or "fixed on Themi's side") shows when the page reloads; the background job then
  finds it sorted and does nothing.
- CF1 to CF9 were built in one go at Michael's request (2026-11-27), with `make
  test-changed` along the way and one `make lint` and `make test-all` at the end.
