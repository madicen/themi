# Account migration: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| MG1 | Account migration: the ownership registry | Account migration | [x] 2026-12-14 |
| MG2 | Account migration: pairing two Themis | Account migration | [x] 2026-12-14 |
| MG3 | Account migration: export and the dry run | Account migration | [x] 2026-12-14 |
| MG4 | Account migration: import | Account migration | [x] 2026-12-14 |
| MG5 | Account migration: cut-over and hand-over | Account migration | [x] 2026-12-14 |
| MG6 | Account migration: the family link | Account migration | [x] 2026-12-14 |
| MG7 | Account migration: a cancel reaches the new Themi | Account migration | [x] 2026-12-14 |
| MG8 | Account migration: the household sees nothing new during the window | Account migration | [x] 2026-12-14 |
| MG9 | Account migration: Old household only with a family link | Account migration | [x] 2026-12-14 |

Design source: the [Themi Account Migration Plan](https://claude.ai/artifact/QqXdVuedryweKLqQy7DCLP).
Any member's account can move from one Themi to another as a signed, encrypted bundle: a dry
run, a cut-over, then a 30-day hand-over window before the old copy is purged. Nothing the
household owns leaves. The Teen plan's KN8 uses it; it works the same for any adult, and a
whole household can move to a new server with the same bundle format. Decided in the plan:
the window is 30 days; for separated parents who each run a Themi, one guardian can't move a
child alone (the other confirms, or the move waits), no data is copied across without both,
neither Themi shows the other household's calendar, contacts or messages through the child,
and a move never ends the other parent's guardian link.

### MG1 · Account migration: the ownership registry
Status: [x] 2026-12-14
Depends on: none
Read first: the plan's "What moves and what stays"; `themi/modules/` (how a module declares
its schema track); every module's tables.
- Each module declares an ownership class per table it keeps: member-owned (moves),
  household-owned (stays) or shared (stays; she may take a copy). Core tables too.
- A test fails a module with a table that declares nothing, so every new feature is
  migratable from day one.
Energy: none.
Tests: every table has a class; a module without one fails the test.

Notes:
- `themi/migration/ownership.py`: `Ownership` and `Owned`. The core's 200 tables are in
  `CORE`; each module has `Module.ownership` (`own.tables({...})`), on all 24 modules that
  keep tables. `problems(db, made_by, registry)` catches:
  - a table its track made with no class;
  - a table declared by the wrong track, or declared but missing;
  - a member-owned table with no owner column or parent;
  - a missing column or parent.

  `build(db, modules)` applies every track to an empty database and returns each track's
  tables. FTS shadow tables follow their index.
- How a member's rows are found, for MG3's exporters: `by` (the column holding her id:
  `member_id`, `owner_id`, `assignee` for tasks, `id` for members) or `via` (parent table
  and the column pointing at it, which may chain: routine_ticks → routine_items → routines).
  `choice`: "history" (chat, replies, talks, facts, prompt outcomes: moves if she chooses) or
  "energy" (the energy model: moves or resets).
- **Addition to the plan:** a fourth class, `local`. It covers this instance's own workings
  about her: sign-ins, passkeys, linked accounts and their tokens, her AI keys, caches of
  Google (calendar, email), the outbox and pending cards. Those never travel ("secrets never
  travel") and are purged with her old copy. Without it, they would have to be member-owned
  and then excluded by hand.
- Classification calls worth checking:
  - Rows the household shares stay (household): Together and shared chores (tasks with no
    assignee), lists with no owner, the household's routines and facts.
  - Everything in the Children modules is household: the health records and stories her
    parents keep.
  - The wall's chore chart, recipes and cooking notes are household.
  - Places, liaison items and takeout favourites are shared.
- CLAUDE.md gains the rule. Test: `tests/unit/test_ownership.py`.

### MG2 · Account migration: pairing two Themis
Status: [x] 2026-12-14
Depends on: MG1
- A one-time code shown on the target; each instance learns the other's public key. A
  paired-instances list in settings, each one removable.
Energy: none.
Tests: a code pairs once and expires; the keys are kept (private key encrypted at rest); an
unpaired instance is refused.

Notes:
- New module `account_migration` (`themi/migration/`: module.py, pairing.py, crypto.py,
  pages.py, schema/, setup/). It's in the family template, `default_modules`, the entry
  points and package data, and its group is Behind the scenes.
- Keys: each Themi makes Ed25519 (signing) and X25519 (receiving) pairs once, in
  `migration_identity`. The private halves are encrypted with the instance's cipher
  (`encrypt_bytes`).
- Pairing (`keys.pairing`):
  - On the target, an admin taps "Show a pairing code" on /migration (Admin menu). The code
    is 12 characters (ABCD-EFGH-JKMN, no look-alikes), kept hashed, good for 15 minutes and
    once.
  - On the source, an admin enters the target's address and the code. The source POSTs a
    signed offer (code, name, address and both public keys) to `POST /migration/pair` on the
    target. The target checks the code and the signature, keeps the source, and answers
    with its own signed offer, which the source checks and keeps.
  - Five wrong codes in a row void every code still showing.
  - Either side removes the other from its paired list. `peer(sign_public)` raises
    `NotPaired` for any other Themi; MG3 and MG4 use it to refuse bundles.
- The real send is httpx to the other Themi. Tests use the ASGI client and a second
  in-memory Themi (`other_themi` in tests/scenarios/test_migration.py), so no network.
- **Setup:** each Themi needs `THEMI_PUBLIC_URL`; the pairing address is
  `<that>/migration/pair`.
- Golden routes.json gains /migration (GET, POST) and /migration/pair. The key count is 102.

### MG3 · Account migration: export and the dry run
Status: [x] 2026-12-14
Depends on: MG2
- Per-class exporters. The dry run shows her the counts per data class and what stays behind,
  before anything leaves.
- The bundle: a manifest (schema version, member, data classes, row counts, hashes) and one
  file per class plus attachments, encrypted to the target's key and signed by the source.
  Secrets never travel (OAuth tokens, bot tokens, passwords).
- References to other members of the old household become plain names.
Energy: none (the energy model is member-owned data; it moves or resets, her choice).
Tests: the dry run's counts; no secret in a bundle; the signature and the encryption; a
household-owned row never in it.

Notes:
- `bundle.py`: `Exporter` (her rows by the MG1 registry, following `by`, or `via` chains to
  her parent rows), `dry_run`, `export`, `pack`/`unpack`, `seal` and `open_bundle`. `moves.py`:
  `Moves` (`keys.moves`), with `dry_run(member, choices)` and `bundle(member, peer_id,
  choices)`.
- Data classes: `account` (the core's own tables), each module's track by name, and
  `history` and `energy` (each only if she ticks it). The dry run counts the rows per class
  that go, what she left out (deleted at purge), and what stays behind, in words.
- The bundle file is JSON: `{themi_bundle, from, to, sealed, signature}`.
  - `sealed` is the inside, encrypted to the target's X25519 key (ephemeral X25519, HKDF,
    AES-GCM). `signature` is the source's Ed25519 signature over `sealed`; it's checked
    before opening.
  - The inside is a manifest (format 1, each track's schema version, the member, classes
    with row counts and sha256, attachment hashes) plus one file per class
    (`classes/<name>.json`) and `attachments/<sha256>` for every blob. Each hash is checked on
    opening.
- Secrets never travel: local tables are never read. A member-owned column encrypted with
  this Themi's key (`sealed`: members.birth_date; `sealed_bytes`: feedback_pictures.data,
  guide_originals.data) is opened into the sealed bundle, for MG4 to encrypt again with its
  own key.
- People: a column with a foreign key to `members` becomes `{"$me": true}` (hers) or
  `{"$person": "<name>"}` (anyone else). MG4 turns those back into her new id, or NULL.
- Page /migration/move ("Move my account", You menu): the dry run with the two choices, then
  "Make the bundle", which downloads `<name>.themi-bundle`. Only adults start their own move;
  young adults and children wait for MG5.
- MG1 gains two checks: a `via` parent must have an `id`, and a bundle from a newer format
  is refused.
- Golden routes.json gains /migration/move (GET, POST). The key count is 103.

### MG4 · Account migration: import
Status: [x] 2026-12-14
Depends on: MG3
- A staging area; signature and hash checks (a bad bundle is refused); a migrator chain per
  data class so an older bundle upgrades; new ids with the old ones kept as aliases.
- Import is idempotent: the same bundle twice changes nothing the second time.
Energy: none.
Tests: a tampered bundle refused; an older bundle upgraded; links between her items still
resolve; a second import changes nothing.

Notes:
- `importer.py`: `Importer` (`receive`, `staged`, `apply`), `upgrade`, and `MIGRATORS`
  (format n to n+1; empty while the format is 1). `Moves.receive` and `bring_in` are for
  admins. Migration `0002_imports.sql` adds `migration_imports` (the staging area, one row
  per bundle by sha256, with the sealed bundle kept) and `migration_aliases`.
- Receiving: the sender must be paired (`NotPaired`), then the signature, the seal and every
  hash are checked (`BundleError`). Nothing is written for a refused bundle.
- Applying:
  - Upgrade first. Her member row comes in as a member (not an admin), with no Telegram id
    until MG5's re-pair.
  - Tables go in parents-first order (by their foreign keys among the moved tables). Each
    row gets a new id and its old id is kept as an alias.
  - Links between her rows resolve, including ones to rows that come later
    (tasks.due_before_task): those are set after.
  - A link to anything that didn't come (the old outbox, another member's `$person`) is left
    empty, or the column's default if NOT NULL. A row that still can't land is counted in
    `report.skipped`, and a table this Themi doesn't keep in `report.not_here`.
  - `$text` and `sealed_bytes` columns are encrypted with this Themi's key.
- Idempotent: the same bundle again finds its row and returns the same member and report.
- The /migration page gains "Bring an account in": upload, "Check it" (staged, with counts
  per class), then "Bring it in".
- No golden change.

### MG5 · Account migration: cut-over and hand-over
Status: [x] 2026-12-14
Depends on: MG4
- The old copy frozen read-only and visible to her alone; the new one active. Telegram re-pairs
  with the new bot and the old chat gets one closing message. Per-member keys re-wrapped.
- Until 30 days pass she can cancel, and the old copy becomes her live account again. Then the
  old copy and its keys are purged, with receipts. Trust tiers reset to the lowest for anything
  touching the new household's shared things.
- The old household gets one message that she has moved, nothing about her choices. Both
  instances keep an audit record (when, which classes, counts; never contents).
- A child moves only alongside a guardian, into a Themi where that guardian is a member, and
  with the other guardian's confirm (the plan's decisions above).
Energy: none.
Tests: rollback within the window; purge after it; the one message; the audit record without
contents; a child's move waits for the second guardian.

Notes:
- `Moves` gains `start`, `confirm`, `cancel`, `bundle_of`, `hold`, `held_reply`, `purge_due`
  (job `migration.purge`, every 6 hours), `purge` and `receipts`. Migration
  `0003_moves.sql` adds `migration_moves` (waiting, handover, cancelled, purged; the sealed
  bundle is kept for her to download during the window), `migration_confirms`,
  `migration_receipts` and `migration_audit`.
- Cut-over: when no guardian's confirm is still needed, the bundle is made and kept, the move
  is in its hand-over for 30 days, and messages go out:
  - one closing message to her (kind `migration.closing`);
  - one line to each other adult of the old household, "Erin has moved to another Themi."
    (kind `migration.moved`, LOW), with nothing about her choices;
  - an `out` audit record (event and class counts, never contents).
- Her old copy is held read-only through a new core hook, `Services.account_holds`, which
  three places check:
  - the agent: anything she says gets the module's `held_replies` answer, "This account has
    moved to …: read-only until …";
  - the outbox (`Outbox.holds`): nothing new reaches her except the closing and read-only
    kinds;
  - `Kit.checked`: no change on the website except /migration/move (cancel, download) and
    /logout.
- Cancelling within the window lifts the hold, drops the kept bundle, and is audited.
- Purge after 30 days: her member-owned rows (left-out choices too) and local rows (sign-ins,
  linked accounts and tokens, her AI keys) are deleted, deepest via-chains first, then her
  member row. If something of the household's still names her, the row is anonymised
  instead. There's a receipt per table and a `purged` audit.
- On the receiving Themi (MG4's apply):
  - an `in` audit record;
  - trust tiers reset: member_tiers rows for family-scope categories are dropped, so they
    start at the lowest;
  - `bring_in` returns her invite code for this Themi's bot (/start CODE): the Telegram
    re-pair.
- Who may move:
  - adults start their own;
  - a young adult's move needs one guardian's confirm;
  - a child's move starts with a guardian who has their own open move to the same Themi, and
    every other guardian confirms, or it waits;
  - the child comes in only after that guardian's import, and is linked to them there;
  - after the purge, a child keeps her profile and links here while a guardian of hers stays
    (no deletion of the other parent's link).
- Per-member keys "re-wrapped": the `sealed` and `sealed_bytes` columns are encrypted again
  with the new Themi's key on import (MG4). Her own AI keys and tokens are local and never
  travel.
- **Not done (follow-ups):**
  - Cancelling doesn't reach the new Themi. Its admin removes the copy brought in, if any
    (there's no cross-instance notice yet). Done in MG7.
  - "Guardians see nothing new" during the window isn't enforced on guardian views beyond
    the hold. Done in MG8.
- Golden jobs.json gains migration.purge.

### MG6 · Account migration: the family link
Status: [x] 2026-12-14
Depends on: MG5
- After a move she can keep a link to her old household: a read-only view of the family
  calendar, the ask for the shared car (KN3), and the old household as contacts. Either side
  ends it at any time.
Energy: none.
Tests: the view is read-only; either side ends it; nothing else of the old household shows.

Notes:
- `family_link.py`: `FamilyLinks` (`keys.family_links`). Migration
  `0004_family_links.sql` adds `migration_family_links` (side 'out' on the old Themi, 'in' on
  the new).
- Making a link: a third choice on /migration/move, "Keep a family link". At the cut-over the
  old Themi opens the 'out' side with a random key, which goes in the bundle's manifest
  (`family_link`). The new Themi opens her 'in' side on import.
- The new Themi asks the old one over `POST /migration/link`. Each request is signed by the
  new Themi's paired key, carries the link's key, and is no more than 5 minutes old. The old
  Themi answers only:
  - `calendar`: the family calendar's events for two weeks, from `calendar_entries` on the
    calendars Themi keeps for the family. Nobody's own calendar is included.
  - `contacts`: the old household's adults by name, without anyone mid-move.
  - `end`.

  Anything else is refused ("no more"), and there's no write path.
- Either side ends it:
  - her, on /migration/family ("Old household", You menu), which tells the old Themi;
  - an admin of the old household, on /migration's "Family links".

  A request on an ended link gets 410, and her side marks it ended too.
- **Not done:** "the ask for the shared car" waits for KN3 (the shared car isn't built); it
  joins the link's `WHAT` then. A child's move opens no family link.
- Golden routes.json gains /migration/family (GET, POST) and /migration/link. The key count
  is 104.

### MG7 · Account migration: a cancel reaches the new Themi
Status: [x] 2026-12-14
Depends on: MG5, MG6
Read first: the plan's "How a move runs" ("Until the window ends she can cancel, and the old
copy becomes her live account again") and "Safety and privacy". MG5's Notes ("Not done").
- Cancelling a move in its hand-over tells the new Themi: a request signed by the old Themi's
  paired key, no more than 5 minutes old, naming the bundle by its hash and nothing else. A
  move still waiting for a guardian never left, so its cancel tells nobody.
- If the new Themi can't be reached, the notice waits and is sent again until it's answered
  (a job), and the move's line on /migration/move says it's waiting.
- The new Themi: a bundle only staged is dropped; a bundle brought in is undone: her copy
  there (her own rows and that Themi's workings about her) is removed the way MG5's purge
  removes one, with receipts and an `in` audit record. The bundle is refused if it's brought
  again. Its admins get one line, "Erin's move was cancelled on <old Themi>: the copy brought
  in here is removed." A family link she kept ends on both sides.
- A child moves only alongside her guardian: cancelling the guardian's move cancels the open
  move of each child of theirs to the same Themi, and her notice goes before theirs.
Energy: a new outbox kind, `migration.cancelled` (to the new Themi's admins, LOW): "neither";
it says nothing about anyone's energy.
Tests: the cancel undoes a brought-in copy (rows, member, receipts, audit); a staged bundle
is dropped; the same bundle is refused afterwards; an unreachable Themi gets the notice later;
a request not signed by the paired Themi, or too old, changes nothing; the guardian's cancel
takes her child's with it; a waiting move's cancel sends nothing.
Notes:
- `cancel.py`: `CancelNotices` (on `Moves.notices`). Migration `0005_cancel_notices.sql` adds:
  - `migration_notices` (old side: what's still to be told, tries, last error);
  - `migration_cancelled` (new side: bundles refused from now on);
  - `migration_imports.cancelled_at`;
  - `migration_undo_receipts` (new side: a receipt per table).
- `Moves.cancel` (still sync) queues a notice for a move in its hand-over. It's named by the
  sha-256 of the kept bundle, the bytes she downloads, so no new column on the move. The page
  sends it at once; job `migration.notices` (every 15 minutes) sends what's left, with no
  limit on tries. /migration/move says "still telling <Themi>" until it's answered.
- The notice is `POST /migration/notice`: `{sha, what: "cancel", from, at, signature}`,
  signed by the paired key, 5 minutes fresh. A wrong signature, a stale notice or a stranger
  gets 403 and changes nothing.
- On the new Themi:
  - a staged bundle is marked cancelled (its bytes dropped, out of the staged list, apply
    refused);
  - an applied one is undone with the purge's own code, now shared as `removal.py`
    (`remove_rows`, `remove_member`; MG5's `purge` uses it too, unchanged in behaviour), with
    receipts and an `in` / `cancelled` audit;
  - either way the sha goes in `migration_cancelled`, so the bundle is refused if brought
    again;
  - its admins get one LOW line (kind `migration.cancelled`, energy "neither").
- A notice for a bundle never received still records the sha, so a later upload is refused.
- The guardian's cancel cancels each open move of a child of theirs to the same Themi first,
  so her notice is sent before theirs. A waiting move's cancel queues nothing.
- A family link she kept ends on both sides: the old side's at the cancel; the new side's
  goes with her member row.
- Golden jobs.json gains migration.notices; routes.json gains /migration/notice. No new
  service key.

### MG8 · Account migration: the household sees nothing new during the window
Status: [x] 2026-12-14
Depends on: MG5
Read first: the plan's "Safety and privacy" ("During the hand-over window the old copy is
read-only and visible to her alone; guardians see nothing new"). MG5's Notes ("Not done").
- At the cut-over her old copy is held on her member row (`members.held_until`, the window's
  end), and the hold is lifted by a cancel. The household's lists leave a held member out:
  `list_members`, `everyone`, `member_by_name`, `list_children` and `children_of`. So every
  job, page, card and message that works over the household stops showing her or acting for
  her: no wall column, morning lines, shared-task picks, child-stage cues or cards, and her
  guardians' /children page doesn't show her. She can still sign in and see her own things
  (read-only, MG5), by her own id.
- Her linked accounts stop syncing during the window (Gmail picks only accounts of members
  not held; the calendar sync already goes through `list_members`), so nothing new of hers
  lands in the old copy.
- After the purge, a child whose other guardian stays keeps her profile here (MG5): her hold
  is lifted then.
Energy: none (no new data stream or outbox kind; a held member's streams stop).
Tests: during the window she's in no household list, her guardians' /children page doesn't
show her, her stage's cues don't go out, her Gmail isn't synced; a cancel brings her back; a
child kept by a staying guardian is back after the purge.
Notes:
- Core migration `0216_member_holds.sql`: `members.held_until`. `AccountStore.hold_member(id,
  until | None)`. The cut-over sets it to the window's end. A cancel clears it, and so does a
  purge that keeps a child's profile for the guardian who stays.
- The household's lists leave a held member out (`NOT_HELD` in the store): `list_members`,
  `everyone`, `member_by_name`, `list_children` and `children_of`. So everything that works
  over the household stops showing her or acting for her:
  - jobs, the wall, morning lines and shared-task picks;
  - the children service's `in_stage_now`: the stage modules' cues, cards and asks;
  - the guardians' /children page.
- `get_member` and `guardians` are unchanged, so she still signs in and reads her own copy by
  her id (MG5's hold keeps it read-only), and the move's confirms and purge still see her
  guardians.
- Decided (Michael, 2026-12-14): hiding a member who moved from the whole household for the
  30 days is right for someone old enough to run their own Themi.
- Gmail's `due_accounts` skips a held member's accounts. The calendar sync goes through
  `list_members`, so it skips them too.
- A child moving with her guardian is held from her own cut-over, so the guardian who stays
  doesn't see her during the window. After the purge, the profile he keeps (MG5) is back on
  his /children page.
- Test wiring changed: `Scenario.member(name)` in tests/scenarios/harness.py looked people up
  with `member_by_name`, which now leaves out a held member. It finds the id by name in
  `members` and uses `get_member`, so a test can still talk as her.

### MG9 · Account migration: Old household only with a family link
Status: [x] 2026-12-14
Depends on: MG6
- "Old household" (/migration/family) shows on the More page only for a member with a family
  link open on this Themi. A menu entry may say who it shows to (`MenuEntry.shown`, a check on
  the member); the bar's pinnable pages follow the More page.
Energy: none.
Tests: no link, no entry; a link brought in shows it; ended, gone again. The family menu
(test_menu) is as it was before MG6 for a household without links.
Notes:
- `MenuEntry.shown` (`modules/web.py`): an optional check on the member, applied by
  `Menu.more_groups` after `admin_only`. The bar's pinnable pages come from `more_groups`, so
  they follow it.
- "Old household" shows only while `FamilyLinks.hers(member)` finds an open link on this
  Themi. Ended, it's gone again. The page itself still answers (it says there's no link).
- test_menu: the expected You groups no longer list "Old household" (a household without
  links). Its stand-in member gained an `id`, since an entry's check may read it.
