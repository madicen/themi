# Milestone 2: Trust and memory: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| 11 | Trust tiers engine | 2 Trust and memory | [x] |
| 12 | Approvals in Telegram | 2 Trust and memory | [x] |
| 13 | Rules: drafts and locking | 2 Trust and memory | [x] |
| 14 | Memory and context repair | 2 Trust and memory | [x] |
| 15 | Website v1: sign-in, dashboard, personal settings | 2 Trust and memory | [x] |
| 16 | Website v1: admin, tiers, rules, AI backend pages | 2 Trust and memory | [x] |
| 17 | Chat commands: /pause, /tracking, /site | 2 Trust and memory | [x] |

### 11 · Trust tiers engine
Status: [x] (2026-10-24)
Depends on: 09
Read first: "Trust tiers, rules and context repair"; "Testing" → Trust tiers row.

Build:
- Migration for `action_categories` (seeded with the plan's table, tiers and caps) and
  `pending_actions`, plus an append-only `action_audit` table.
- `themi.autonomy`:
    - `stage(category, member, summary, payload, executor)`: runs immediately at Tier 2 (and
      records it), otherwise creates a pending action and returns its id.
    - `resolve(id, decision, by_member)` with decisions approve, decline and snooze.
    - An executor registry. Executors are idempotent and receive the payload.
    - `grant_tier2(category, via_rule_id)` refuses capped categories.
    - `escalate(category, reason)` (Tier 3 behaviour) drops to Tier 1 until `resume(category)`.
- Snoozed items resurface later, via the receptivity hook.
- Make side-effect tools in the registry call `stage` instead of acting directly. Add a test
  that fails if any side-effect tool bypasses it.

Tests:
- Every state transition. A capped category can never reach Tier 2. Escalation and resume.
  Executor failures leave the action in a retryable state. The audit log is complete.
- Only the member an action belongs to (or an admin, for family-level categories) can resolve it.

Done when: there's no path from a tool to a side effect that skips the tiers. Commit.

Notes:
- Category keys (migration 0008):
    - Can become automatic: `email_mark_read`, `email_archive_noise`, `grocery_list_add`,
      `calendar_write`.
    - Capped at Tier 1: `email_reply`, `safeway_cart`, `doordash_order`, `vendor_call`,
      `habit_trial`.

  A CHECK constraint (`tier <= max_tier`) means even raw SQL can't make a capped category
  automatic.
- Scope, a refinement of the plan's "or an admin, for family-level categories": household
  actions (`grocery_list_add`, `calendar_write`, `safeway_cart`, `doordash_order`) can be
  answered by their owner or any admin. Personal ones (email, vendor calls, habits) only by
  their owner, not even an admin, because they act on that person's inbox or behalf.
  `open_for(member)` follows the same rule.
- API: `Autonomy(store, executors)`.
    - Staging and resolving: `await stage(category, member, summary, payload, executor)` and
      `await resolve(action_id, Decision.APPROVE | DECLINE | SNOOZE, by=, snooze_for=)`. Both
      return an `Outcome(action, message)`, where `message` is a short PDA-safe line for the
      person.
    - Tiers: `grant_tier2(name, via_rule_id=, by=)` and `revoke_tier2` (admin only, capped
      categories raise `CappedCategory`). `escalate(name, reason)` (no actor; it's the system)
      and `resume(name, by=)` (admin only).
    - Escalation keeps the grant but makes `effective_tier` SUPERVISED until `resume`.
    - Lookups: `open_for`, `awaiting` (pending only), `resurface_snoozed()` (call it from the
      scheduler; it returns actions so prompt 12 can re-send them) and `audit_trail()`.
- Executors: `executors.register("gmail.archive")(async fn(payload, ctx) -> str)`.
  `ctx.idempotency_key == f"themi-action-{id}"`; pass it to any external API that supports
  idempotency. A failed execution leaves the action `failed`, and approving it again retries.
  Automatic actions that fail are left open the same way.
- Tool side: `@staged_tool(name, description, properties)` handlers return
  `Proposal(category, summary, executor, payload)`. The registry stages it and tells the model
  either "Staged for approval (action N)... don't describe it as done", "Done automatically
  ...", or that it failed. `ToolRegistry.register` refuses `side_effect` tools without
  `proposes`, and the reverse. The old `side_effect=` argument on `@tool` is gone.
- `Database.update()` returns a rowcount. Approval claims the action atomically
  (`WHERE status IN (...)`), so a double tap can't execute twice.
- `action_audit` has no foreign keys (it outlives member deletion) and triggers block UPDATE and
  DELETE. Details are kept short (summaries, error class names).
- Not done here, as planned for prompt 12: Telegram approval messages, the yes/no fast-path
  source, reactions, /pending, stale-approval expiry, and scheduling `resurface_snoozed()`.

### 12 · Approvals in Telegram
Status: [x] (2026-10-24)
Depends on: 11
Read first: "How the family uses Themi" → In Telegram (approvals, reactions); "Testing" →
Telegram row.

Build:
- Approval messages go through the outbox: a summary plus **[Go ahead] [Not now]** buttons.
  ✅ on the message approves and 💤 snoozes.
- The result is reported by editing the original message, so the thread stays tidy.
- `/pending` lists open approvals with buttons.
- The yes/no fast path (prompt 09) resolves the single awaiting item.
- Expire stale approvals after a configurable time, with a quiet note.

Tests (scenarios):
- Stage, tap Go ahead, executor runs and the message is edited.
- A 💤 reaction snoozes, and the item resurfaces after time advances.
- The partner's tap on someone else's approval is rejected.
- `/pending` with several items.

Done when: the scenarios pass. Commit.

Notes:
- `themi.core.approvals.ApprovalsUI(autonomy, outbox, ttl=3 days)`. `install(services)` adds:
    - an autonomy pending listener,
    - `button_handlers["approval"]`,
    - a reaction handler: ✅ 👍 👌 approve, 💤 ⏰ snooze,
    - an awaiting source for the yes/no fast path,
    - the `/pending` command.

  `ApprovalsUI.resolve(action_id, decision, by)` is the one entry point. It edits every
  approval message for that action to show the result. The website (prompt 15) should call it
  too, so Telegram messages get tidied when someone approves on the site.
- "Not now" and 💤 snooze, which is gentler than declining. "no", "nope", "skip it" and
  "leave it" decline. The agent now has `LATER_WORDS`, and `services.Decision` is
  yes/no/later.
- Priority: `autonomy.stage(..., interactive=True)` is set by staged tools during a
  conversation, and sends the approval as `Priority.REPLY` even in quiet hours. Background
  staging uses `NORMAL`. An approval answered before its queued message went out has that
  message withdrawn (`outbox.cancel`).
- Messages: approval messages are tracked in `approval_messages` (action to outbox row), and the
  Telegram message id comes from the outbox once sent. Edits go through `outbox.edit()`, which
  is shielded. The architecture test still forbids `edit_text` anywhere else.
- Commands: `services.commands["/name"] = async (member, argument) -> None`. Commands never go
  to the model; unknown ones fall through to it. Prompt 13 adds `/rules` and prompt 17 adds
  `/pause`, `/tracking` and `/site`.
- Periodic work is now declared on the App as `app.periodic: list[PeriodicTask]`, which the
  runtime registers:
    - `outbox.flush` every 30 s
    - `approvals.resurface` every 5 min
    - `approvals.expire` hourly

  Later prompts append to this list in `build_app`. The harness `run_periodic(name)` runs one
  by hand.
- Text gotcha found by the tests: "Nothing is waiting on you right now" was softened by the
  shield, because "right now" is a level-0 demand phrase. Canned texts must avoid demand
  phrases even when they're neutral. `test_approval_texts_pass_the_strictest_pda_check` guards
  this.
- Family-scope approvals go to the member who triggered them. Admins see them in `/pending`, and
  answering from there edits the owner's message too.
- Fix (2026-10-25, found in a `make dev` session, failing scenarios first): a bare "yes" went to
  the one waiting card even when Themi had asked a different question after it, so "yes, add it
  to my tasks" approved a grocery item the person had just turned down. `AwaitingItem` now
  carries the Telegram ids of the messages that asked it (`message_ids`, from
  `approval_messages` and `rule_messages`). The fast path skips an item if any later outbound
  message (not an edit) contains a "?"; the model gets the "yes" with the item still listed
  as waiting. The model has no tool to answer cards, so in that case the person uses the
  buttons or a reaction. That includes a card whose same-turn reply ends in a question.

### 13 · Rules: drafts and locking
Status: [x] (2026-10-24)
Depends on: 11, 12
Read first: "Trust tiers, rules and context repair" → Rule locking; "Testing" → Rules row and
scenario 2.

Build:
- Migration for `rules` (summary, text, kind: policy | autonomy_grant | standing_reminder,
  category, status draft | locked | expired | discarded, proposed_by, affects, timestamps).
- A `propose_rule` tool creates or updates a draft and sends the proposal message: *"Proposed
  Rule: [summary]. A YES locks this in, or we keep brainstorming."* with a **[Lock it in]**
  button.
- Locking requires a YES or a tap from the affected member. A partner's YES does not lock it.
  Locking an `autonomy_grant` rule calls `grant_tier2`, which respects caps.
- Drafts expire quietly after 14 days (scheduler job).
- `/rules` lists locked rules and drafts.
- The prompt builder includes all locked rules in the stable section of every request.

Tests:
- Plan scenario 2 (the partner's YES doesn't lock, Erin's does).
- Expiry. An autonomy grant on a capped category is refused with a gentle explanation.
- The scripted provider's recorded request contains the locked rule text.

Done when: the scenarios pass. Commit.

Notes:
- Safety decision: the model can propose rules, but there's no lock tool. A rule locks only
  when the affected member taps [Lock it in] or sends a bare YES while it's the only thing
  waiting on them. If an approval and a draft are both waiting, "yes" goes to the model, which
  can only point them at the button.
- `affects` is always the proposer, for now. A household rule proposed by Erin is locked by
  Erin. Prompt 34 (the family group) may want rules both partners agree to.
- Autonomy-grant proposals are checked up front. A capped category or a non-admin proposer gets
  a gentle "Not proposed: ..." tool result and no draft. Locking re-checks through
  `grant_tier2`.
- `Rulebook`:
    - Lifecycle: `propose`, `lock(rule_id, by)` and `discard`. Each edits every proposal message
      for that rule.
    - `unlock(rule_id, by)` is for the website (prompt 16) and revokes an autonomy grant.
    - `add_standing_reminder(member, summary, text)` creates a locked rule directly. It's for
      context repair (prompt 14), which the person explicitly asked for.
    - Lookups: `locked()`, `locked_texts()` and `drafts(member)`.
- The system prompt now says to capture rules with `propose_rule` and never treat drafts as
  agreed. Locked rule texts are appended in order (`Services.rules()` reads
  `rulebook.locked_texts()`). This changes the cached system prefix only when a rule is locked
  or unlocked.
- Periodic: `rules.expire_drafts` runs hourly. A draft lapses 14 days after its last update.
- New statuses: `discarded` (said no), `expired` (lapsed) and `unlocked` (retired later).

### 14 · Memory and context repair
Status: [x] (2026-10-24)
Depends on: 13
Read first: "Trust tiers, rules and context repair" → Context repair; "Testing" → Context
repair row and scenario 5.

Build:
- Migration for `facts` (family or member scope, subject, fact, pinned, source, timestamps)
  with an FTS5 index, and `context_repairs` (complaint, diagnosis, fix, timestamps). Move
  prompt 09's temporary `remember_fact` storage here.
- Retrieval: pinned facts always go in the prompt. Unpinned facts are retrieved by FTS match
  against the incoming message (top 5).
- A `report_forgotten_context` tool runs the four-way diagnosis:
    - never stored → store pinned
    - stored but not retrieved → pin
    - stored wrong → correct
    - included but ignored → promote to a `standing_reminder` locked rule
  It replies with what it found and changed.

Tests:
- Each diagnosis branch.
- Plan scenario 5 (the cat's vet day is pinned and appears in the next request).
- Retrieval ranking basics.
- Repairs are logged.

Done when: the scenarios pass. Commit.

Notes:
- Facts have scope `family` (shared) or `member` (only in that member's conversations).
  `remember_fact` now takes `about: household|personal`. Migration 0011 moved `scratch_facts`
  rows in as household facts and dropped the table.
- Where facts go in the prompt, for caching: pinned facts go in the system prompt. The top 5
  full-text matches for the incoming message go in the user turn under "Possibly relevant
  things you were told before". `Services.facts_for(member, message)` returns `(pinned,
  notes)`.
- `last_shown_at` is stamped whenever a fact is placed in a prompt, pinned or retrieved. Context
  repair counts a fact as "included" if it's pinned or was shown in the last 2 days.
- Repair diagnosis:
    1. FTS-match the complaint plus the correction (top 3, pinned included).
    2. No match means `never_stored`: save it pinned.
    3. A correction whose word overlap with the stored fact is under 0.6 (Jaccard, stopwords
       removed) means `stored_wrong`: correct the fact and pin it.
    4. A match that wasn't recently shown means `not_retrieved`: pin it.
    5. Otherwise `ignored`: `rulebook.add_standing_reminder(...)` creates a locked rule
       "Always keep in mind: ...".

  The tool returns the diagnosis plus a message for the model to relay in its own words. All
  repairs are logged in `context_repairs`.
- Search uses FTS5 with the porter tokenizer, so "refilling" finds "refilled". Query terms are
  meaningful words joined with OR and ranked by bm25. FTS5 is confirmed available in Python
  3.12 (SQLite 3.45) and 3.15 (SQLite 3.54).
- `Memory` methods for the website (prompt 16): `visible(member)`, `pin(id, pinned)`,
  `correct(id, text)`, `forget(id)` and `repairs(member_id)`. None of these check permissions
  yet; the website should only let members edit household facts and their own personal facts.
- Tooling: ruff's SIM905 autofix had flattened word lists (`"""...""".split()`) into
  one-word-per-line lists. It's now ignored in `pyproject.toml`, and the PDA verb list is
  restored.

### 15 · Website v1: sign-in, dashboard, personal settings
Status: [x] (2026-10-24)
Depends on: 10, 11
Read first: "How the family uses Themi" → The management website; "Security and privacy" →
Website.

Build:
- `themi.web`: Jinja2 templates, HTMX (vendored), mobile-first CSS with no build step, light and
  dark themes.
- Auth via a one-time login link. A login-link service creates single-use tokens that expire in
  10 minutes. Sessions use secure, HttpOnly, SameSite=Lax cookies. All POSTs carry CSRF tokens.
  Google sign-in comes in prompt 21.
- Pages:
    - dashboard: pending approvals (approve or decline inline), recent activity, alerts
    - my settings: quiet hours, daily limit, PDA shielding on/off and strength, tracking-input
      toggles

Tests (FastAPI TestClient):
- Link expiry and single use.
- CSRF rejection.
- A member can't see or modify the other member's settings.
- An approval from the dashboard runs the executor.

Done when: a member can sign in from a link and manage their own settings. Commit.

Notes:
- Login links:
    - Opening `GET /login/{token}` only shows a Continue button. `POST /login/{token}` consumes
      the token. That's deliberate: Telegram fetches link previews, which would otherwise burn
      the link. Prompt 17's `/site` should still send with link previews disabled.
    - `WebAuth(store).create_link_token(member)` makes a link (10 minutes, single use, stored as
      a SHA-256 hash).
    - `themi login-link <name>` prints `{base}/login/{token}`. `site_base_url()` uses
      `THEMI_PUBLIC_URL` when set, otherwise `http://127.0.0.1:<port>`.
- Sessions:
    - `web_sessions` holds token hashes with a sliding 30-day expiry and a per-session CSRF
      token.
    - The cookie `themi_session` is HttpOnly and SameSite=Lax, and Secure only when
      `THEMI_PUBLIC_URL` is https. Local http dev therefore works, while Tailscale Funnel gets
      Secure cookies.
- CSRF: every POST needs a `csrf` form field or an `X-CSRF-Token` header. `base.html` sets
  `hx-headers` so HTMX requests carry the header automatically. A missing or wrong token
  returns 403 with a friendly "page was out of date" message.
- Pages:
    - `/`: open actions with Go ahead, Not now and Leave it; the last 12 outcomes; admin
      escalation alerts; and failed-action notes.
    - `/settings`: personal settings only.
    - `/signed-out`, `/logout` (POST).
    - Approvals go through `app.approvals.resolve`, so the Telegram message gets edited too.

  Routes never take a member id, so there's nothing to tamper with, and a `member_id` field
  posted in a form is ignored.
- Assets:
    - HTMX 2.0.11 is vendored at `web/static/htmx.min.js`. Its SRI hash was checked against
      htmx.org's published value; 2.0.4 is no longer shown in their docs.
    - A strict CSP allows `'self'` only. The `htmx-config` meta tag turns off injected indicator
      styles so the CSP holds.
    - Templates and static files ship in the wheel (checked).
- Structure:
    - `install_site(web, SiteContext(app, base_url, secure_cookies))` is called from
      `create_app` when a `SiteContext` is passed. Prompt 16 should add its pages in
      `themi/web/site.py` or a sibling module, using the same `current`, `checked` and `page`
      helpers. Consider moving them to a small module once there are more routers.
    - `Runtime` now takes `public_url` and builds the `SiteContext`.
- Tests: the `scenario` fixture moved into `tests/scenarios/harness.py`, which is registered as a
  pytest plugin, so integration tests can use the full app too. Website tests drive the
  FastAPI app over `httpx.ASGITransport` in the same event loop as the fakes; `TestClient`'s
  separate loop would clash with the PTB client.
- New runtime dependencies: jinja2 and python-multipart.
- Not done here: Google sign-in is prompt 21, and the admin, tiers, rules and AI pages are
  prompt 16.

### 16 · Website v1: admin, tiers, rules, AI backend pages
Status: [x] (2026-10-24)
Depends on: 06, 13, 14, 15
Read first: "How the family uses Themi" → management website; "AI backend" (per-member backend
paragraph).

Build:
- Family (admin only): members, roles, invites, timezone, takeout budget, staples list.
- Trust tiers: each category with its tier, an auto toggle (only where allowed, and turning it
  on creates and locks an `autonomy_grant` rule on behalf of the admin), and a resume button
  for escalated categories.
- Rules and memory: locked rules, drafts, facts (pin, unpin, edit, delete), repair log.
- AI backend (per member, self-service): provider and model per task, a fallback chain editor,
  API key entry (write-only, stored encrypted, shown masked), and a connection test button.

Tests:
- Admin-only enforcement.
- Keys never rendered back.
- Toggling auto on a capped category is impossible.
- Connection test success and failure against the scripted provider.

Done when: every setting named in the plan's website section exists. Commit.

Notes:
- Pages:
    - `/family`: admins only (403 "Admins only" for members).
    - `/tiers`: everyone can see it; only admins can change it.
    - `/knowledge`: rules and memory.
    - `/ai`: self-service AI settings.
    - The nav shows Family only to admins.
- Page modules (`admin_pages.py`, `knowledge_pages.py`, `ai_pages.py`) each expose
  `routes(kit) -> APIRouter`. `Kit` (in `themi.web.kit`) provides:
    - `current(request)` and `admin(request)`
    - `await checked(request, admin=)`, which checks CSRF and returns `(session, form)`
    - `page(...)`, `with_flash(request, template, session, ...)` and `redirect(url, message)`

  New pages should follow the same pattern.
- Tiers:
    - "Make automatic" calls `rulebook.grant_automatic(admin, category)`. That creates a locked
      autonomy-grant rule ("Automatic: <label>") in the admin's name; ticking the switch counts
      as the explicit confirmation.
    - "Ask first again" calls `revoke_automatic`, which retires that rule.
    - Capped categories render no button, and a forged POST gets the "always needs a yes"
      explanation.
- My AI:
    - Keys are write-only. The form shows "saved (leave blank to keep)" or "not set", and never
      any characters of the key.
    - A blank key keeps the saved one; ticking "Remove saved key" clears it.
    - Chains have up to 3 slots, each with an optional model override.
    - "Test the first choice" calls `router.test_connection` (HTMX-friendly).
    - Gemini backends show the free-tier data-use note.
    - The page calls `ensure_defaults`, so new members see the keyless free-tier backend.
- Memory edits go through `Memory.can_edit`: household facts can be edited by anyone, personal
  facts only by their owner. Forged POSTs for someone else's personal fact are refused.
- Flash messages are URL-encoded in the cookie, because invite instructions contain line
  breaks. `.flash` uses `white-space: pre-line`.
- Test helpers: `tests/fixtures/web.py` (a plugin) provides the `site` fixture plus
  `web_client`, `sign_in` and `csrf_of`.

### 17 · Chat commands: /pause, /tracking, /site
Status: [x] (2026-10-24)
Depends on: 15
Read first: "How the family uses Themi" → Chat commands; "Security and privacy" → Transparency.

Build:
- `/pause [topic] [duration]` with natural-language equivalents via a tool. Topics map to
  outbox message kinds. Pauses expire automatically.
- `/tracking` lists, in plain words, every input Themi watches about the member asking, with
  toggle buttons. It never reveals the partner's data.
- `/site` sends a one-time login link (prompt 15).
- `/link gmail` is a stub that says it's coming (prompt 21 replaces it).
- Register all commands with Telegram (`setMyCommands`).

Tests:
- Pause suppresses and then resumes the right kinds.
- Tracking toggles take effect and are reflected on the website.
- The /site link works exactly once.

Done when: the commands work end to end in scenarios. This is the milestone 2 gate. Commit.

Notes:
- Pause topics map to outbox `kind`s (`themi.channels.pauses.TOPICS`):

  | Topic | Kinds |
  | --- | --- |
  | meals | meal |
  | laundry | laundry |
  | maintenance | maintenance |
  | tasks | task |
  | habits | habit |
  | approvals | approval, rule |
  | notes | relay |
  | everything | every proactive message |

  Later prompts must send their proactive messages with these kinds: prompt 20 uses `task` and
  `habit`, 31 `laundry`, 33 `maintenance`, 34 `relay`, 35 `meal`.
- How pauses behave:
    - A pause holds normal and low messages of matching kinds until it ends. Nothing is dropped.
    - A pause outranks a deadline, because the person explicitly asked.
    - Replies and urgent messages are never held.
    - `/resume` calls `outbox.release_held(member)`, so held messages are re-evaluated at the
      next flush (quiet hours and limits still apply).
- Durations: today (until local midnight, the default), tonight (until the end of quiet hours),
  tomorrow, Nh/Nd/Nw/Nm, "a week", "an hour". The maximum is 30 days. Plain-words equivalents
  are the `pause_messages` and `resume_messages` tools.
- Commands:
    - Register with `services.add_command(name, handler, description)`. `/pending` and `/rules`
      were moved onto it.
    - `services.command_menu()` feeds `TelegramChannel.publish_commands`, which is called after
      start in the runtime and the harness.
    - `/help` lists `services.command_help`.
- `/tracking` shows only the asker's own inputs. Its buttons (`kind="tracking"`) toggle a setting
  and edit the list in place. The website's settings page reflects the change.
- `/site` sends `{services.site_url}/login/{token}` with `link_preview=False`, which becomes
  Telegram's `link_preview_options.is_disabled`. `Runtime` sets `services.site_url` from
  `THEMI_PUBLIC_URL`, or the local address. Outbox rows have a new `link_preview` column.
- `/link` is a stub (`LINK_SOON`). Prompt 21 replaces the handler with the Google flow.
- Milestone 2 gate: the code is complete. Real-world use waits on the milestone 1 setup (bot
  token, Gemini key).
