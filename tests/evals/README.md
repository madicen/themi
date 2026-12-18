# AI behaviour evals

Each supported provider should still pick the right actions and keep replies
PDA-safe. These evals check that against real models. They're opt-in and never
part of `make test-all`.

```sh
GEMINI_TEST_API_KEY=... make evals             # Gemini (the default; free tier is fine)
ANTHROPIC_API_KEY=... make evals PROVIDER=claude
THEMI_EVAL_OLLAMA_MODEL=qwen3:8b make evals PROVIDER=ollama
```

`providers.py` lists the environment variables for each provider. Use test
keys, never the family's own. For Gemini the evals read only
`GEMINI_TEST_API_KEY` (from the environment or `.env`) and skip without it, so
the family's `GEMINI_API_KEY` in the same `.env` is never used.

## What a case checks

`cases.json` holds the cases. Each one is a message from Erin or her husband,
in a fresh household (the seeded family), with optional setup such as a
staged approval or a task. A case checks four things:

- **Tools.** Every tool in `expect` is called, nothing outside `expect` and
  `allow` is called, and nothing in `forbid` is called.
- **Arguments.** `args` checks the values: `lt`, `gt`, `equals` and `contains`,
  or `_json`, a list of words that must appear in the call's arguments.
- **Reply text.** `reply_must` and `reply_must_not` are regular expressions
  matched against the reply.
- **PDA safety, for every case.** No demand phrasing at the speaker's
  strictness, and nothing that looks like an energy score. Quoted `> ` lines
  are exempt.

A case says what its household has in `setup` (`household.py` lists the steps): a linked
device or account (`{"linked": "oven"}`), a child in a stage (`{"child": "baby"}`), or
something Themi did earlier, which runs its own tool with no model
(`{"did": ["create_list", {"name": "Packing"}]}`; arguments left out are blank). The fakes
come from the steps; `with` adds one that only has to be there. Every step has a dry run in
`tests/integration/test_eval_runner.py`.

Every tool is expected by a case, or has a reason in `tests/unit/test_eval_coverage.py`: that
test is in the default run, so a new tool without its case fails there (EV6).

Cases whose `requires` tools aren't built yet are skipped.

## Output

Pass rates are printed by category, and the failing cases are listed with the
reason. A JSON copy goes to `results/`, which git ignores. For Gemini's free
tier, see the next paragraphs; `THEMI_EVAL_PACE` adds a fixed pause between cases if needed.

Cases that no model answered are counted separately as "couldn't run", not as
passes or failures. After three of those in a row the run stops, so it doesn't
burn through a quota that's already used up.

Free-tier quotas can be small, so each model's calls are capped per minute
(`THEMI_EVAL_RPM`, 10 by default), and a fallback model can share the load.
What we use, about 700 requests a full run:

    THEMI_EVAL_MODEL=gemini-3.5-flash-lite THEMI_EVAL_FALLBACK_MODEL=gemini-3.1-flash-lite \
      make evals

That takes an hour and a half, and the free tier allows 500 requests a day for each model,
so a whole run uses most of both models' day. The nightly job runs a seventh each morning
(`--part 1/7` on Monday to `7/7` on Sunday), about 130 requests. By hand, run a slice:
`make evals EVAL_ARGS='-k energy'` or `make evals EVAL_ARGS='--part 2/7'`. The limits for a key are listed at
<https://ai.dev/rate-limit>.

The plumbing has its own dry run in the default test run,
`tests/integration/test_eval_runner.py`. It uses the real Gemini adapter
against a fake Gemini over HTTP.

## Judging a failure (EV8)

One failure says little: the model varies. Before changing anything, look at the case's record
across every saved run:

```sh
.venv/bin/python -m tests.evals.history --failing        # under 80% over their last 10 runs
.venv/bin/python -m tests.evals.history --case list-under  # each run: calls, answers, replies
.venv/bin/python -m tests.evals.history --since 20261218   # only runs saved from that day
```

Each saved case keeps a short hash of what it checks (`case_hash`; its `_note` doesn't count),
so a case changed since counts its old runs apart and starts afresh. Each call keeps whether
Themi refused it and what it answered the model, cut short (EV7). Then, as the EV rules say:
Themi is wrong (a failing test, then the fix), the case is too narrow (a person would be happy:
widen it with a dated `_note`), or it's noise (it passes most runs: leave it). A forbidden call
Themi refused did nothing, and doesn't fail a case.

The nightly job's summary ends with the list for its own run (its results are uploaded, so
the record across nights is the downloaded artifacts in `results/`).

## Comparing two setups (P5)

One run can't tell a real change from noise. To compare, repeat each case and
time it:

```sh
make evals EVAL_ARGS='--repeat 3'                   # the tool groups (today)
make evals EVAL_ARGS='--repeat 3 --routing all'     # every tool on every call
.venv/bin/python -m tests.evals.compare tests/evals/results/gemini-groups-....json \
    tests/evals/results/gemini-all-....json
```

Each result keeps its run number, each model call's seconds (less any wait for
the per-minute pace) and the tools sent with the first call. The summary gives
the medians, and lists flaky cases (passed some runs) apart from failing ones.

`compare` scores both runs again with today's cases, lists the cases that always
passed in one and always failed in the other first (the real differences), and
gives a verdict under the rule agreed before the runs: the second wins if it
passes no fewer cases (give or take one), no case goes from always passing to
always failing, and it's at most 20% slower. `rescore` reads a saved run with
its repeats and timings too.

Three repeats of both setups is about 600 requests: on the free tier, run it in
the background, one setup at a time.

## The embedding router's threshold (P7b)

`test_router_thresholds.py` scores the word lists with embeddings added (as
`THEMI_TOOL_ROUTING=embeddings` runs them), and embeddings alone, on P3's eval
over the eval and routing cases, at thresholds from 0.5 to 0.9:

```sh
make evals EVAL_ARGS='-k thresholds -s'
```

It embeds with `GEMINI_TEST_API_KEY` and keeps the vectors in
`results/embeddings.db`, so only new or changed texts are embedded again. The
free tier counts each text as a request (100 a minute), so a first run waits
out the limit once or twice.

## Conversation mode (CM1c, CV8)

`conversation_cases.json` holds turns in conversation mode: a message from the speaker and
any open tasks. Since CV1 the agent with tools answers each one (the sidecar CM1c ran is
gone; a case's `reply` is unused). Each case runs in a fresh household with `/chat on` and
checks what went through (look-ups aside): every tool in `expect` is called, with its
`words` in the arguments (or the named open `task`), and nothing else bar `allow`. Most of
CM1c's cases expect nothing: venting, "someday", hypotheticals, someone else's job, a pasted
scam, a partner's burnout. The `erin-*` cases are Erin's real turns (CV8, her say-so).

```sh
make evals EVAL_ARGS='-k conversation'
```

The end of the run prints precision (nothing made that wasn't meant) and recall (nothing
meant that was missed) for each kind of item, and saves them to `results/sidecar-*.json`.
Precision is the one to watch: a wrong task is worse than a missed one. The scoring itself
is unit-tested without a model (`tests/unit/test_sidecar_scoring.py`).

## Several things in one message (F80h)

The `multi` cases in `cases.json` ask for several things at once, on a ladder of six
`rung`s: two asks that don't touch (1), the second refers to the first (2), one depends on
another's result, such as an errand before an event (3), a correction inside the message
(4), a correction over `turns` (5), and a whole plan that hangs together (6). They come
from bug #324 and the Mimi food exchange of 4 Dec.

They're checked by what the household looks like afterwards, not by which tools ran
(`state`, read from the stores by `state.py`): the events (timed, never all day, in
`order`), the tasks, the list items and groceries, and `no_duplicates`. A failing case
lists each part first ("events ok, order ✗, no_duplicates ok"), then what's wrong. Each
`reply_each` pattern must match some reply, so a reply that does three things but tells of
two fails. Calendar cases set up Erin's linked calendar, the home (`home`), places with their
drives (`place`, `leg`), events already there (`event`) and facts (`fact`), all on fakes.

They take several model calls each, about 80 requests for the set, so a full run leaves
them out. Run them as their own slice:

```sh
make evals EVAL_ARGS='-k multi'
```

The summary adds the pass rate by rung. Each message and turn is in `routing_cases.json`
too, as kind `multi`, so `make router-eval` (no model) catches a missing tool group.
