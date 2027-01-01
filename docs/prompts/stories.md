# Stories: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| SY1 | Stories: the module, the built-in stories and the Stories page | Stories | [x] 2027-01-01 |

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
