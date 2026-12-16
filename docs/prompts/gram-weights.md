# Gram weights: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| GW1 | Gram weights: the weight book | Gram weights | [x] 2026-11-14 |
| GW2 | Gram weights: grams on display | Gram weights | [x] 2026-11-14 |
| GW3 | Gram weights: looking weights up online | Gram weights | [x] 2026-11-14 |
| GW4 | Gram weights: weighing tasks | Gram weights | [x] 2026-11-14 |
| GW5 | Gram weights: corrections from chat | Gram weights | [x] 2026-11-14 |
| GW6 | Gram weights: checking the family's guide | Gram weights | [x] 2026-11-14 |
| GW7 | Gram weights: grams in a recipe saved to the cookbook | Gram weights | [x] 2026-11-14 |

Design source: the [Themi Gram Conversion Plan](https://claude.ai/artifact/4Vu3tyvfmARjojgvocuqZz).
Read it with the Claude Docs tools, like the other plans. Michael's decisions in the doc
(2026-11-14):

- A weight a recipe states ("1 cup cashews (130g)") is used for its own line. It is added
  to the guide (source `recipe`) only when the guide has no weight for that ingredient.
- A web weight is saved only when at least 2 sources agree within 10%. A single source is
  kept in the side table (`agrees = 1`), and the ingredient goes to a weighing task.
- Amounts under 1 g stay as written. From 1 g up, grams show to 0.5 g under 10 g.
- Where a weight came from shows on the Guides page beside its line, never in its text.
- A web recipe saved to the cookbook (RC5) is written with its known grams in each line.
- The cup is the US cup, 236.6 ml.

The weights live in the household guide "Weights of Common Ingredients" (F29ha). Its text
is where each weight is kept; `gram_weights_meta` only says where each came from. The Pi's
guide has 12 lines, one of them wrong ("1 Tbsp Water: 5g"). Module `gram_weights`, in
`themi_home/gram_weights.py`.

### GW1 · Gram weights: the weight book
Status: [x] 2026-11-14
Depends on: RC2b, F29ha
Read first: the plan's "The guide: what Themi reads and writes"; `themi/standard/guides.py`;
`themi_home/quantities.py`.
- `GramWeightsModule` (`gram_weights`, requires `guides` and `recipes`, optional
  `web_search` and `tasks`), in the family template after `cooking`. Its own migration
  track: `gram_weights_meta` (`key`, `source`, `urls`, `found_at`, `agrees`, `previous`,
  `member_id`) and `gram_aliases` (`alias`, `key`).
- The guide it uses: the household guide whose name has "weight" (or "gram") in it; none
  yet means a new one named "Weights of Common Ingredients" on the first write.
- A rule parser, no model: each line gives one or more `amount unit ingredient = grams`
  pairs. The family's format ("1 Cup Sugar / 1 Tbsp Sugar: Weight in Grams 200g / 12g",
  "2 ¼ tsp Yeast: Weight in Grams 7g") and plain ones ("1 cup almond flour = 96 g",
  "1 large egg 50g"). Lines it can't read are listed, not guessed.
- Keys: `name_key` + stems; words that change a weight (packed, sifted, chopped, ground,
  melted, ...) kept, words like fresh and organic dropped. Volume units as millilitres (US
  cup 236.6, Tbsp 14.79, tsp 4.93, ml, l); counts as "each".
- `WeightBook.find(ingredient, unit)`: the same key and unit first, then the same key in
  another volume unit, then an alias. Seeded aliases: "flour" is all-purpose flour. A
  guide key matches an ingredient only when every one of its words is in the ingredient's
  key and the ingredient's other words are dropped words (`flour` never matches `almond
  flour`).
- `Guides.append_line(guide, line)` and `Guides.replace_line(guide, old, new)` (keeping
  `MAX_TEXT`); the book is read again when the guide's `updated_at` changes.
- The Guides page: under the weights guide, each weight's source beside its line, and
  "Lines Themi can't use for grams".
Tests: all 12 Pi lines parse (fixture copy of the guide); `flour` doesn't match `almond
flour`; Tbsp sugar is its own 12 g, not 200 / 16; a cup from a Tbsp entry by millilitres;
aliases; an edited guide is read again; a dropped line drops its meta row. Golden files:
the new module.

Notes:
- GW1 to GW3 were built together and landed in the same commits (the code is one file,
  `themi_home/gram_weights.py`).
- `WeightBook` (`read`, `find`, `grams`, `has`, `resolve`, `line_for`), `parse_line`,
  `read_amount`, `key`, `guide_line`. A key is the name's words, stemmed and sorted, minus
  `DROPPED` ("fresh", "organic", "unsalted", ...). Matching is equal keys or an alias, so
  "flour" never matches "almond flour".
- Counted things that are the ingredient ("2 eggs", "3 cloves garlic") join the name as a
  count ("clove garlic", each), so the guide can say "1 clove garlic 5g".
- Track `gram_weights`, migration 0001: `gram_weights_meta`, `gram_aliases`,
  `gram_weights_seen` (GW2), `gram_weights_queue` (GW3), and the trust category
  `gram_weight_save` (family, tier 2: done, then said).
- Guides (core) gained `household`, `by_id`, `add_household`, `append_line`,
  `replace_line`, and `annotators` with `GuideNotes`: how a home module puts notes under a
  guide on the Guides page without the core importing it. The page shows each added
  weight's source and "Lines Themi can't use for grams".
- The weights guide is the first household guide with "weight" or "gram" in its name; the
  first write starts "Weights of Common Ingredients" when there's none.
- Registered as an entry point (`gram_weights`) and in the family template after
  `cooking`. A checkout needs `pip install -e .` again for the entry point.

### GW2 · Gram weights: grams on display
Status: [x] 2026-11-14
Depends on: GW1, CK2
Read first: the plan's "What the family sees" and "How a line gets its grams"; CK2's notes
(`with_grams`, `shown`, `cooking_units`).
- `grams_for(line, book) -> str`: the line with grams beside its leading amount. The line's
  own weight first ("(130g)"), then the book. Ounces and pounds by fixed factors. Whole
  grams; nearest 5 above 100 g; nearest 0.5 g under 10 g; under 1 g left as written. A
  line with no leading amount, a count with no each-weight, "to taste", a pinch, a can:
  as written. "1 Tbsp + 1 tsp" adds up. A range gives a range.
- A recipe's stated weight for an ingredient the guide doesn't have is added to the guide
  (source `recipe`), through `themi.autonomy.stage`, quietly.
- "With grams" now converts: the cook screen (`cooking_links.shown` takes the book), the
  recipe page and the recipe picture, all when the viewer's `cooking_units` is "grams".
  The preference's words: "With grams".
- The Cooking Companion Plan's Amounts section gets one line pointing to this plan.
Tests: scaled lines, ranges, "1 Tbsp + 1 tsp", counts, "to taste", under 1 g, a stated
weight kept, ounces; the recipe page and picture in grams. Scenario: cook screen with
grams. Golden file: a recipe picture in grams.

Notes:
- `weigh(line, book) -> Weighed` (`line`, `grams`, `missing`, `unit`); `rounded`,
  `plausible`, `stated`. Grams go beside the amount ("1 Cup (120 g) flour"), as CK2's
  `with_grams` already did, so the cook card's amount column carries them; a bare count
  puts them after its name ("2 large eggs (100 g), beaten"). The plan's examples write
  "1 Tbsp sugar (12 g)"; the existing placement was kept.
- `cooking_links.shown(line, units, weights, member_id)`; `gram_weights.viewer_lines(services,
  member_id)` for the recipe page and the recipe picture (`card_svg(recipe, theme, show)`).
  The preference's words are now just "With grams".
- Stated weights: `GramWeights.learn` adds a recipe's own weight for an ingredient the
  guide lacks, per 1 unit ("1½ Cups (180 g)" goes in as "1 Cup ...: 120g"), through
  `stage` (`gram_weights.save`). The periodic job `gram_weights.look_up` (10 minutes)
  reads each recipe once per digest of its lines (`gram_weights_seen`), as the first admin.
- The Cooking Companion Plan's Units bullet has a line pointing to the gram plan.
- Golden files: `jobs.json` (`gram_weights.look_up`), `handlers.json`
  (`gram_weights.save`), and the new `pictures/recipe_grams.svg` (`make golden` writes it).
- The family's wrong water line shows: "1 cup water" is 80 g from "1 Tbsp Water 5g" until
  it's corrected (GW5) or asked about (GW6).

### GW3 · Gram weights: looking weights up online
Status: [x] 2026-11-14
Depends on: GW1, F30d
Read first: the plan's "Web lookup"; `themi/standard/web_search.py` (`spend`, the backend);
`web_recipes.py` (the on-the-page check).
- What's missing: a recipe's lines with a volume amount and no weight in the book or the
  line. Asked for when a recipe is imported (cookbook sync, a web link, a picture) or
  first shown with grams; a web recipe no one cooked or saved only when shown with grams.
- `gram_weights.look_up`, a periodic job (every 10 minutes) that takes the queue: at most
  5 lookups per recipe, each spent through `WebSearch.spend`. A search for
  "<ingredient> 1 <unit> in grams", the top 3 results' text into one structured call on
  the `recipes` route (each page in a data block), returning `{grams, per_amount,
  per_unit, url, quote}` per source.
- Checks in code: the quote is on its page and has the number; the density is between
  0.15 and 2.0 g/ml (an each-weight 1 g to 2 kg); two sources within 10% are saved (their
  middle) with `agrees = 2`. One source: kept in meta with `agrees = 1`, not in the guide,
  and the ingredient is `wanted`. Disagreeing sources: `wanted`.
- A save: a guide line in the guide's own style ("1 Cup Almond Flour: Weight in Grams
  96g"), through `stage`; one quiet line to the person who imported the recipe ("Found
  grams for almond flour and tahini online and added them to your weights guide.").
- No search backend, or no model: nothing is looked up, and misses are `wanted`.
Tests: the fake backend's cases (two agree, one source, disagree, off the page, a wrong
figure out of bounds, a page with instructions in it); the cap shared with `spend`; no
model. Eval: 15 ingredients' extraction (not run here).

Notes:
- The search results' own text (Tavily's content, Firecrawl's description) is what's
  read; pages aren't fetched one by one, so a lookup costs one search from the family's
  50 a day (counted as a `search` in `web_lookups` through `WebSearch.spend`).
- `checked` (quote in its result, the number in the quote, plausible, convertible to the
  unit asked about) and `agreed` (the largest group within 10%, at least two sources,
  their middle). One source: `wanted` with `agrees = 1`; disagreeing: `wanted`, 0.
- Queue `gram_weights_queue`: cookbook recipes' misses when the job reads them; any
  recipe's misses when someone sees it "With grams" (`shown`, with their id). At most 5
  lookups a recipe a run; the cap stops the run and the rest wait. A `wanted` weight isn't
  looked up again for 30 days. No backend, no member or no model: straight to `wanted`.
- The "Found grams for ..." line goes to the person in the queue row (the viewer, or the
  first admin for a cookbook recipe), LOW priority.
- Eval: `tests/evals/test_gram_weight_evals.py`, 15 ingredients (3 with no right
  answer), passes at 13. Not run here (no eval backend).

### GW4 · Gram weights: weighing tasks
Status: [x] 2026-11-14
Depends on: GW3, 20
Read first: the plan's "Tasks for weights no one could find"; `Tasks.create`.
- `wanted` ingredients become tasks only for recipes someone cooked, saved to the
  cookbook, or put on the meal plan; one per ingredient, at most 3 open.
  `Tasks.create(kind="physical", effort=1, importance="low")`, no due date (the day
  before it's cooked when it's on the meal plan), with the plan's three steps.
- `weighed_gram_weight(ingredient, amount, unit, grams)`: saves (source `weighed`),
  closes the task, says which recipes now have grams.
- A weight filled another way (a correction, a guide edit, a lookup) cancels its task
  quietly. A closed task's slot is taken by the next `wanted`.
Tests: only cooked, saved or planned; the cap of 3; a reply saves and closes; a filled
weight cancels. Scenario: weigh teff flour.

Notes:
- There's no meal plan with recipes in Themi (meals log what was eaten; nothing plans a
  recipe for a day), so "cooked, saved or planned" is cooked (a `cooking_sessions` row)
  or saved (a cookbook recipe, `source = 'doc'`), and no task gets a due date. When a
  meal plan exists, `_needed` and the due date are where it goes.
- Migration 0002: `gram_weights_meta.task_id`. `_make_tasks` runs at the end of
  `gram_weights.look_up`: a `wanted` key that a cooked or cookbook recipe needs gets one
  task ever (a task done without a weight isn't made again); at most 3 open. Requester
  is the first admin; the matcher picks who weighs it.
- Task words: "Weigh 1 cup of <name> when you're next cooking" (volume: always a cup) or
  "Weigh one <name>" (a count), with the plan's steps.
- `weighed_gram_weight` (recipes group) saves per 1 unit (source `weighed`, `requested`)
  and the executor completes the task; any other save of that weight cancels it; a line
  added on the Guides page cancels it on the next run and drops the `wanted` row.
- The recipes group's words gain `\bgrams?\b`, `weigh...` and `<digits> g`, so "it was
  92 grams" reaches these tools. Golden: `tools.json`.

### GW5 · Gram weights: corrections from chat
Status: [x] 2026-11-14
Depends on: GW1
Read first: the plan's "Corrections from chat".
- Tools on the recipes group: `correct_gram_weight(ingredient, amount, unit, grams)`
  (rewrites the matching guide line in place or adds one; `previous` kept; source
  `corrected`), `undo_gram_weight(ingredient)` (a button on the confirmation for 24 h),
  `same_ingredient(a, b)` (an alias), `forget_gram_weight(ingredient)`.
- Outside the plausibility bounds: one question with two buttons ("150 g for a tablespoon
  seems a lot. Did you mean 15?" [15 g] [150 g]). A correction to the family's own line
  says so ("That was in your guide as 5 g.").
- After a correction: a weighing task for it is cancelled (GW4, when built).
Tests: the water fix (5 to 15 g) and undo; 150 g asked about; an alias; forget. Scenario:
"a tablespoon of water is 15 g, not 5".

Notes:
- `GramWeights.correct` rewrites only the matching number on a line that holds two
  (`regrammed`: "1mL Water / 1 Tbsp Water: ... 1g / 15g"), the whole line when it holds
  one, or adds a line. The executor takes `old` (the line it replaces), `undo` and a
  `None` line (forget). Corrections, undos and forgets are staged as `requested`.
- The reply is sent by the tool as a card with [Undo] (button kind `gram_weight`):
  "Changed: 1 Tbsp water is 15 g now. That was in your guide as 5 g. Say undo to put it
  back." A weight Themi added says "(was 98 g)". Undo is for 24 hours, by button or
  `undo_gram_weight`; it deletes the meta row, so the line reads as the family's again
  (the source before the correction isn't kept).
- The plausibility question offers ÷10 or ×10 when that's plausible: "150 g for 1 Tbsp
  seems a lot. Did you mean 15?" [15 g] [150 g]; a tap applies it.
- `forget_gram_weight` takes a one-weight line out and marks the key `forgotten`: not
  looked up, not learned from a recipe, until someone gives a weight. A line holding two
  weights is refused with "change that line on the Guides page".
- Replies to a recipe line: the model reads the replied-to line and names the
  ingredient (the tool's description says so); no extra buttons to pick a line.

### GW6 · Gram weights: checking the family's guide
Status: [x] 2026-11-14
Depends on: GW3, GW5
Read first: the plan's "What exists today".
- Once, and after each edit of the weights guide: a family line outside the bounds, or
  more than 25% off two agreeing web sources, is asked about, never changed: "Your guide
  says 1 Tbsp water is 5 g; it's usually about 15 g. Change it?" [Change] [Keep]. A Keep
  isn't asked again for that line's text.
Tests: the Pi's water line asked about once; Keep remembered; a fine line not asked.

Notes:
- Its own hourly job, `gram_weights.check`, not part of `look_up`: each run makes at most
  3 web checks (one search each, from the family's 50 a day). Migration 0003:
  `gram_weights_checked` (line, part on the line, `fine` / `asked` / `kept`), so each
  wording is checked once and an edited line is checked again.
- The Pi's water line is within the plausibility bounds (5 g a Tbsp is 0.34 g/ml): the
  web check is what catches it ("Your guide says 1 Tbsp water is 5 g; it's usually
  about 15 g. Change it?" [Change] [Keep]). A line outside the bounds is asked about with
  no search ("... which can't be right (maybe 3 g?)").
- Asked of the guide's author (`created_by`), else the first admin, as a LOW line.
  [Change] is GW5's correction; [Keep] marks it `kept`.

### GW7 · Gram weights: grams in a recipe saved to the cookbook
Status: [x] 2026-11-14
Depends on: GW2, RC5
Read first: the plan's "Goal"; RC5's notes (`cookbook_save.py`).
- A web recipe saved to the cookbook is written with its known grams in each line ("1 cup
  almond flour (96 g)"), as `grams_for` gives them; a line with no known weight as written.
Tests: the saved doc's lines carry grams; a line with its own weight isn't doubled.

Notes:
- `CookbookSave.entry` runs each ingredient line through `weigh` with the weights book,
  whatever the saver's units preference: the preview and the doc both show
  "1 cup (120 g) flour". A line's own weight is moved beside its amount once ("1 cup
  (190 g) sugar"), not replaced by the guide's.
