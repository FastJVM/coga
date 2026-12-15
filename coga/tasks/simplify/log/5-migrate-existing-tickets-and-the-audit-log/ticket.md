---
title: 5 Migrate existing tickets and the audit log
status: active
owner: nicktoper
created: 2026-12-04 22:45
contexts:
- coga-dev/principles
- coga/git
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
  - name: review-design
    assignee: owner
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    contexts:
    - coga/steps/code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
step: 7 (review)
agent: claude
---

## Description

After tickets 3 and 4, no Coga command writes `coga/log.md`, but every repo
still carries it. In most checkouts it also holds unpublished lines. Three
things still read it as live state:

- the `created:` ordering fallback (`logfile.first_activity_map`);
- the legacy recurring-ledger guard (`recurring.LegacyLedger`);
- the publishers that merge its lines into the base (`ticket_git.merged_log`
  and its kin).

**Owner decision (2026-12-07, design session): drop the legacy history
instead of splitting it.** The file is deleted. Its contents stay in Git
history only. Before the delete, the migration keeps two facts on a
best-effort basis (2026-12-14): each ticket's creation time and each
recurring template's serviced period. There is no split into `events.log`, no
`coga/log/retired/` backfill and no legacy session log. This supersedes
steps 2 and 5 of the original seed, and the "same history" done criterion
for `show`/`usage`. The command is the packaged `bootstrap/migrate` ticket
that ticket 1 shipped, not a `coga_edge` module. Ticket 1's owner decision
settled that.

Adopters must learn they need it: `coga validate` warns, naming the command,
while `coga/log.md` exists. A release note says the same.

Done when:

- `coga launch bootstrap/migrate -- --apply` backfills `created:`, seeds the
  ledgers and deletes `coga/log.md`;
- a second run reports `Nothing to do.`;
- an old-layout fixture repo migrates cleanly;
- tickets and templates whose log lines are readable keep their order and
  serviced period (best-effort; see owner decisions);
- this repo validates without the new warning after its own migration
  commit;
- the suite passes.

Consequence the owner accepted: after the migration, `coga show`,
`coga usage`, phone-home movement counts and the `coga status` "updated"
column only see events in `events.log`, session and retired logs. Events
from before the upgrade are gone from these reports.

### Owner decisions (2026-12-14, design review)

These override any conflicting wording elsewhere in the ticket.

1. **The log is transient; the migration is best-effort.** Nothing in
   `coga/log.md` is worth a refusal. `created:` and `serviced_period:` are
   kept when they can be read cheaply, and are nice to have, not
   correctness state. Log content never causes a conflict: anything
   unreadable, undecodable, malformed or unresolvable is a note and is
   skipped, and the file is deleted anyway. Accepted consequences, stated
   in the release note:
   - a ticket that gets no `created:` loses its age, which shifts
     megalaunch and `--order-by created` order once;
   - a template that gets no seed may re-run its current period once;
   - `recurring_activity.check_activity` may flip between active and
     inactive once old human events vanish;
   - unpublished lines are lost.
2. **No Git in the command.** `bootstrap/migrate` keeps its "no Git, no
   commit, no log line" promise. The operator commits and pushes the
   result (`git add -A <coga root>`). The session publish may push the
   ticket backfills first, which is harmless.
3. **Other checkouts and ticket branches need no special machinery.** Run
   the migration in each checkout. Leftover `coga/log.md` files are deleted
   on sight. Fail loud with Git's own error where Git refuses a pull, and
   add no reconciliation code.
4. **Tickets with no log line** are left alone and listed as notes.
5. **The agent merges and migrates this repo without a final gate.** The
   owner reverts or fixes it if something breaks.
6. The publisher guard ships in this ticket. There is no validate warning
   for a missing `created:`; ticket 6 decides that.

### Acceptance criteria

**Command and steps** (`src/coga/resources/templates/coga/bootstrap/migrate/ticket.py`)

- [ ] `STEPS` gains three steps after `tickets-to-directories`, in this
      order: `created-backfill`, `recurring-ledger`, `drop-shared-log`. The
      contract stays the same: report by default, `--apply` performs, and
      every step plans before any step applies. Only the conflicts listed
      below refuse the run (exit 1, nothing written).
- [ ] **created-backfill.** For every ticket without a `created:` key,
      parked and loose tickets included, insert
      `created: <first_activity_map value>`, formatted with
      `ticket.CREATED_FORMAT`. The step inserts one line, after `owner:`,
      else after `status:`, else just before the closing `---`, and leaves
      every other byte unchanged.
      - Skip with a note: a ref with no usable log line, a ticket whose
        frontmatter does not parse, a ticket with an invalid `created:`, and
        a linked or symlinked ticket.
      - Recurring templates are not tasks and are skipped.
- [ ] **recurring-ledger.** From `created|reused recurring/<name> for
      <period>` lines, write each template's greatest valid period with
      `recurring_state.write_serviced_period`. It never lowers an existing
      value. A package-backed job's carrier is seeded from the package
      ticket. Anything else skips with a note: an invalid name, a template
      that is unresolvable or disabled, a malformed line, or a malformed
      existing `serviced_period:`. It does not delete finished run tickets.
      That stays with simplify/9.
- [ ] **Reading the log.** A read error, or bytes that are not valid UTF-8,
      must never crash the run. Decode with `errors="replace"`, or skip the
      bad records, and treat an unreadable file as empty with a note.
- [ ] **drop-shared-log.** Delete `coga/log.md` when it is a regular file,
      tracked or not, clean or dirty. A symlink or a non-file at that path
      is the only conflict.
- [ ] Idempotent: the delete runs last, and a second run prints
      `Nothing to do.` and exits 0.
- [ ] Output: one line per change, such as
      `created-backfill: would set created: 2026-06-24 21:56 in coga/tasks/x/ticket.md`,
      `recurring-ledger: would write serviced_period: 2026-W49 in <path>` or
      `drop-shared-log: would delete coga/log.md`. The closing hint says to
      stage with `git add -A <coga root>`.
- [ ] The packaged `bootstrap/migrate/ticket.md` documents the three steps
      and says the log is deleted. Its committed history stays in Git, and
      unpublished lines are lost. Run the command in every checkout.

**Nothing recreates the file**

- [ ] `coga init` no longer scaffolds `log.md`:
      - remove it from `commands/update.py` `FRESH_SCAFFOLDS`;
      - delete `src/coga/resources/templates/coga/log.md`;
      - update `tests/required_package_resources.txt` and
        `tests/test_packaging.py`.
- [ ] Publishers stage merged `log.md` lines only when the fetched base tree
      still has `<coga root>/log.md`. This applies to `publish_ticket`,
      `_commit_on_base` and any other `merged_log*` caller, wherever they
      live now. Ticket 6 deletes the merge code.

**Adopter notice**

- [ ] `coga validate` reports a `legacy-shared-log` issue (task `(repo)`,
      severity `warn`) while `os.path.lexists(log_path(cfg))`. The message
      names `coga launch bootstrap/migrate -- --apply`. The check runs
      before `validate.run`'s early return on `TaskLayoutError`.
- [ ] `recurring.MIGRATION_HINT` names the same command.
- [ ] New `docs/release-notes/retired-shared-log.md` gives:
      - what is removed and what is kept best-effort;
      - the command, to run in every checkout;
      - the consequences accepted in owner decision 1;
      - the recovery when Git refuses a pull over a dirty `coga/log.md`:
        migrate first, then pull.

      Link it from the release-notes index.

**Tests** (`tests/test_migrate.py`, extending ticket 1's)

- [ ] A fixture with a loose ticket, tickets without `created:` (one of
      them parked), a ref with no log lines, and ledger lines for a local
      template and a package-backed job. Its log includes junk: an
      invalid-UTF-8 line and a malformed line.
      - Report mode changes nothing.
      - `--apply` converts, backfills, seeds and deletes.
      - The second run prints `Nothing to do.`
      - The backfilled diff is one line.
      - `service_order.creation_times` is unchanged for the backfilled refs.
      - `recurring.unmigrated_templates` is empty afterwards.
- [ ] A symlinked `coga/log.md` is a conflict, and nothing is written.
- [ ] `validate` warns before the migration and not after. A fresh
      `coga init` repo has no `log.md` and no warning.
- [ ] Publisher guard: a base without `log.md` gets no `log.md` from a
      checkout that still has one.

**This repo**

- [ ] The agent merges this PR without waiting for the owner (owner
      decision 5). It then runs `coga launch bootstrap/migrate -- --apply`
      on a clean `main` of this repo and commits the result as
      `Migrate: backfill created, seed ledgers, drop coga/log.md` directly
      to `main`. Ticket state never rides a ticket branch, so the migration
      cannot ship inside the PR. Record the commit OID and that
      `coga validate --json` shows no `legacy-shared-log` on the blackboard.

**Docs in the same PR** (grep live docs for `coga/log.md` and `log.md`,
excluding `docs/archive/**`)

- [ ] `coga/git` "Shared audit log" (or the "Logs" section that tickets 3 and
      4 leave) says `coga/log.md` is removed by `bootstrap/migrate`, and
      drops `merge=union` wording only where it no longer applies (ticket 6
      removes the attribute).
- [ ] `coga/cli` and `coga/init` cover the scaffold change and the
      migration command.
- [ ] The `coga/recurring` migration pointer and the `coga/tickets` /
      `coga/lifecycle` wording about the `created:` fallback.
- [ ] `src/coga/resources/prompt.md` base prompt: its "repo-global
      `coga/log.md`" sentence, if tickets 3 and 4 left it.
- [ ] `bootstrap/show`, `bootstrap/usage` help strings that name
      `coga/log.md`. Readers stay as they are; ticket 6 removes them.
- [ ] `coga/tasks/simplify/log/README.md`: the owner decision, the
      changed ticket 5 row, and the reader table note that `coga/log.md`
      is gone after migration.

### Proposed shape

1. **Rebase first.** Tickets 3 and 4 are on `main` (as of 2026-12-14 no
   command appends to `coga/log.md`). The ticket branch is about 170
   commits behind, so rebase it before any code. `coga_edge` may have moved
   (simplify/2). Re-verify every symbol below against current `main`, and
   apply the publisher guard wherever the merge code now lives.
2. **Generalize `Change`** in `bootstrap/migrate/ticket.py`. Today it is a
   move (`source`, `target`). Make it
   `Change(summary: str, path: Path, perform: Callable[[], None])`, or keep
   per-step dataclasses with a `describe()` method. Then `migrate()` prints
   `f"{step.name}: {verb} {summary}"` and `Step.apply` runs each change in
   order. Keep `apply_tickets_to_directories` behavior identical. Its
   messages stay `would move a -> b`.
3. **created-backfill.**
   - Walk the tasks tree as `_tree_files` does: directory tickets plus the
     loose tickets that `loose_ticket_paths(include_parked=True)` finds.
   - Ref = the relative path without `/ticket.md` or `.md`.
   - Read the YAML with `Ticket.parse` to decide. Then insert the line
     textually: after the top-level `owner:` line, else after `status:`,
     else just before the closing `---`. Verify that re-parsing yields the
     same frontmatter dict plus `created`, else skip it with a note.
   - Apply writes with `atomicio.atomic_write_text` to
     `<tasks>/<ref>/ticket.md`, which is the post-move path, because
     tickets-to-directories applies first.
   - Call `first_activity_map(cfg)` once.
4. **recurring-ledger.** Add a private `_Ledger` (a copy of
   `migrate_recurring_state.Ledger`, about 25 lines). simplify/9 deletes the
   original, and a ticket must not import another ticket's code. Use core
   `recurring.valid_template_name`, `resolve_template_source` and
   `period_key_at_least`, plus `recurring_state.read_serviced_period` and
   `write_serviced_period`. Apply calls `write_serviced_period` per
   template.
5. **drop-shared-log.** Plan: `log_path(cfg)` with `lexists`, a regular
   file check, and a conflict for anything else. Apply: `unlink()`.
6. **Validate.** Add `_check_legacy_shared_log(cfg)`. Call it in
   `validate.run` before the `TaskLayoutError` early return, and have it
   return one `Issue(kind="legacy-shared-log", task="(repo)",
   severity="warn")`. Change `recurring.MIGRATION_HINT`.
7. **Scaffold and publisher guard.** Make the `FRESH_SCAFFOLDS` change and
   the template deletion. In `ticket_git.publish_ticket` and
   `_commit_on_base`, skip the `merged_log*` block when
   `git show <parent>:<log_rel>` fails.
8. **Tests, then docs and the release note.** After merge, migrate this
   repo on `main` (see Acceptance).

### Out of scope

- Splitting `coga/log.md` into `events.log`, `coga/log/retired/` or a
  legacy session log. This was dropped by owner decision.
- Removing the readers of `coga/log.md` (`logfile.log_files`'s shared head,
  `first_activity_map`, `iter_log_messages`, `task_log_lines`,
  `last_activity_for`, the phone-home cursor) and `LegacyLedger`. They read
  nothing once the file is gone. Ticket 6 deletes them, together with
  `merged_log`, the carry special cases, `merge=union`, and `trim-log`.
- Removing the `created:` fallback in `service_order.creation_times`
  (ticket 6, once no repo needs it).
- Deleting finished recurring run tickets, and the
  `bootstrap/migrate-recurring-state` / `migrate_recurring_state` command
  itself (simplify/9).
- Rewriting ticket branches or other clones. Each checkout runs the
  migration itself.
- A "run once after upgrade" mechanism (simplify/9's open question).

## Context

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, draft cleanup, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal draft has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: draft                          # CLI state: draft, active, paused, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    agent: codex                           # Optional configured main agent; activation supplies the default if absent.
    contexts:                              # Optional facts to include in every launch; attach only what is needed.
      - service/retries
    skills:                                # Optional ticket-wide procedures, in addition to workflow step skills.
      - infra/testing-conventions
    workflow: code/with-review             # Draft reference or null; live tickets have the frozen mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts, skills, and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow must be selected before activation. Creation with --workflow, or
activation of a draft reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents activation while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

The recurring runner writes delegate on materialized period tickets. It
names the parent template's frozen bootstrap/<name> target.

BLACKBOARD (BELOW THE FENCE)
Keep current decisions and their reasons, verification, next actions, and
blockers here. Update current values in place instead of appending stale copies.

Optional ## Dev records branch:, base:, remote:, reviewed: (the commit OID),
and pr: (the full /pull/ URL). Write one field per line and omit unknown
values. coga/git owns the fields and the workflow that writes them.

Optional ## PR: one fenced YAML mapping of PR-preparation receipts (title,
author, head/base OIDs, review depth, files, review, checks). Record only actual
implementation and evidence, never placeholders; coga/pr-publication/
preparation owns the fields and the publishing workflow the review rules.

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

### Group

Read `coga/tasks/simplify/log/README.md` first. It records the owner's decisions, the reader inventory and the ticket order. Cite code by module and symbol, not line numbers.

### Codebase facts (verified 2026-12-07 against `main` at `4e15b0dac` and ticket 3's branch `origin/coga/simplify-log-3-write-ticket-events-to-the-ticket`)

- `bootstrap/migrate` (ticket 1) is a packaged command ticket.
  - `ticket.py` has `Change`, `Plan`, `Step`, `STEPS` and the Typer
    command `migrate()`.
  - It loads config from `COGA_COGA_OS_ROOT` with `require_user=False` and
    refuses `--apply` under `--read-only` (`SCRIPT_READ_ONLY_ENV`).
  - It never calls `list_tasks`, so it works on a tree discovery refuses.
  - Its `ticket.md` promises "no Git, no commit, no log line". Keep that.
  - `coga/script-tickets` owns invocation, streams and help.
- `logfile.first_activity_map(cfg)` reads only `coga/log.md`.
  - It returns the minimum parseable timestamp per ref, using `_LINE_RE`
    with an optional `v1`.
  - `service_order.creation_times` calls it only for refs whose `created:`
    is missing or invalid.
  - `ticket.CREATED_FORMAT` is `%Y-%m-%d %H:%M`, the same minute clock as
    log lines, so the formatted value round-trips exactly.
  - `ticket.parse_created` rejects anything else.
  - `validate._check_frontmatter_schema` reports `invalid-created`.
  - `create.create_task` writes `created` right after `owner`.
- `Ticket.write` re-renders the whole frontmatter
  (`yaml.safe_dump` canonical order). The backfill must insert one line
  textually so 100+ tickets get one-line diffs.
- Ledger:
  - `recurring.LegacyLedger` and `unmigrated_templates` read
    `iter_log_messages` (only `coga/log.md`).
  - `recurring.serviced_period` raises when a template has no
    `## Recurring` but the log has ledger lines.
  - `coga_edge.migrate_recurring_state` (`Ledger`, `read_ledger`,
    `migrate_repo`) is the reference implementation. simplify/2 moves it to
    `bootstrap/migrate-recurring-state`, and simplify/9 deletes it.
  - `coga_edge.trim_log.trim` refuses while `unmigrated_templates` is
    non-empty and returns "No audit history to trim." when the log is
    missing.
- Writers after ticket 4: none write `coga/log.md`.
  - Ticket 3: `append_log` goes to `events.log` when the ref has a ticket
    directory, else `coga/log.md`. `append_shared_log` always goes to
    `coga/log.md`.
  - Ticket 4 (spec): both go to `coga/log/<session-id>.log`.
  - The remaining re-creators are the base publishers that merge local
    lines: `ticket_git.publish_ticket` (`merged_log`), `_commit_on_base`
    (`merged_log_refs`), `migrate_step_scripts._base_commit`, and the scaffold
    (`commands/update.py` `FRESH_SCAFFOLDS` has `"log.md"`).
- Missing-file readers are already safe:
  - `logfile.log_files` includes the shared log only if it is a regular
    file;
  - `first_activity_map`, `iter_log_messages` and `task_log_lines` check
    `is_file()`;
  - `coga_edge.phone_home` catches `FileNotFoundError`, and its schema-2
    cursor is a movement-ID set, so vanished movements are not counted as
    new.
- Carry:
  - `ticket_git.TicketPaths.carried` includes `log_rel`.
  - `git_carry.save_carried_files` saves only existing files.
    `restore_carried_files` unlinks every carried target and then copies
    back only the saved ones, so an absent `log.md` is carried as a
    deletion.
  - `git/ticket-exit/run.py` excludes `log_rel` from branch commits.
  - `fast_forward_base` restores the saved working log when the published
    commit has no `log.md`, which leaves it untracked.
  - `recurring_checkout._carry_text` routes `log_rel` through
    `git_carry.carry_log_appends`.
- This repo: `coga/log.md` is 1.2 MB with 272 refs, 111 of them live
  tickets. It has 1,419 `recurring/*` lines and 201 `bootstrap/*` lines,
  17 untagged continuation lines, and no CRLF. The working copy has
  unpublished appends and one out-of-order line, so it is not sorted.

### Pointers

- Release notes live in `docs/release-notes/`. `retired-coga-state.md` is
  the closest precedent.
- `coga/edge-code` is no longer relevant: the migration is a packaged
  command ticket (ticket 1's owner decision), not a `coga_edge` module.

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

pr: https://github.com/FastJVM/coga/pull/1363
reviewed: cc1322836af51b05291b5cfa6a6f9678c940394f
branch: coga/simplify-log-5-migrate-existing-tickets-and-the-
base: main
remote: origin

## Owner decisions (2026-12-07, design session, attended)

- **Drop the legacy history; do not split `coga/log.md`.** The design
  step offered two destinations for live tickets' lines: `retired/<ref>.log`
  for every ref, or prepending to `events.log`, which breaks ticket 3's
  prefix check in other checkouts. It also offered two meanings of "freeze":
  keep the bytes plus a marker, or delete the file. The owner chose
  "delete", then clarified it as "drop history entirely". The migration
  keeps only `created:` and `serviced_period:` and deletes the file. The
  history stays in Git.
- The command stays `bootstrap/migrate` (ticket 1's decision). The seed's
  `python -m coga_edge.<module>` wording is stale.

## Design notes

- Why drop works across checkouts with no new machinery: every step is
  idempotent and monotonic, so "fold uncommitted appends" becomes "run it
  again in each checkout".
  - Carry already treats an absent `log.md` as a deletion on ticket
    branches.
  - Branch exits never commit `log.md`.
  - The only re-creators are the base publishers' line merges, hence the
    three-line guard.
- Seeding ledgers happens in the same `--apply`, before the delete. A
  malformed-only ledger is a note (owner decision 1, 2026-12-14), not a
  conflict.

## Implementation (2026-12-15, attended)

- No rebase needed: the branch was at `origin/main` (`f61e443a9`).
- **Deviation, owner-approved in session:** each backfill step reads `coga/log.md`
  itself (`_read_legacy_log`, private copies of the line regexes), not
  via `logfile.first_activity_map`. That function decodes strict UTF-8, and
  its `UnicodeDecodeError` is not an `OSError`, so it would crash on the
  junk the acceptance criteria require us to tolerate. Same min-timestamp
  rule, so valid logs give identical values.
- `created-backfill` plans nothing when `coga/log.md` is absent, so the
  ~134 "no log line" notes appear only on the run that has the log.
  Parked tickets are looked up by their parked ref (`_v2/x`). In this repo
  they have no lines under it, so they stay without `created:` (notes).
- Publisher guard: `ticket_git.publish_ticket`, `_commit_on_base`, and
  `migrate-step-scripts` `_base_commit` planning (`base_has_log`).
  Megalaunch `_merged_log` is working-tree carry, not a base publisher, so it
  is unchanged.
- No release-notes index existed. Added `docs/release-notes/README.md`,
  linked from `docs/README.md`.
- Dry run on a copy of this repo: 112 changes (111 `created:` one-line
  inserts plus the delete), 0 ledger writes (all templates were already
  migrated; 7 package jobs show "not enabled" notes).
  `service_order.creation_times` was byte-identical before and after. A
  second run printed `Nothing to do.`

## PR

```yaml
title: Retire coga/log.md through bootstrap/migrate
author: claude
author_evidence: >-
  Claude Code authored the implementation. Codex authored the fixes found during peer review with the owner's approval.
head: cc1322836af51b05291b5cfa6a6f9678c940394f
base: 7d70555abca76b62d09618423c6d09c8689664d5
depth: deep
rationale: >-
  The command deletes the legacy log and changes what base publishers can stage. The migration and publication paths have Linux regression coverage.
implementation: >-
  The four migration steps plan before applying. After moving loose tickets, the command inserts creation times, seeds eligible recurring jobs, then deletes the legacy file. Malformed records and unresolvable templates produce notes. Fresh repositories omit the log, base publishers respect its removal, and validation names the migration while the old file exists.
deviations: >-
  The ticket reads coga/log.md itself instead of calling logfile.first_activity_map, which crashes on invalid UTF-8 (owner-approved in session); the result is the same for valid logs. created-backfill plans nothing once coga/log.md is gone, so repeat runs print no notes. Added docs/release-notes/README.md because no release-notes index existed.
limitations: >-
  Post-merge migration of this repository is pending. The real checkout has five existing validation errors on idle-repo-issue. Testing used Linux and Python 3.12.12. Windows, macOS and Python 3.11 floor verification are deferred to release.
files:
  docs/README.md: "Link the new release-notes index."
  docs/release-notes/README.md: "New index of release notes."
  docs/release-notes/retired-shared-log.md: "Release note for adopters."
  src/coga/commands/update.py: "Drop log.md from FRESH_SCAFFOLDS."
  src/coga/logfile.py: "Read legacy ledger messages with UTF-8 replacement so validation can finish and report the migration warning."
  src/coga/recurring.py: "MIGRATION_HINT names bootstrap/migrate."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "Describe what the migrate command does."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Logs section says coga/log.md is retired, plus the publisher guard and pull recovery."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md: "Init no longer scaffolds log.md."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Legacy log wording until the migration."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Migration pointer to bootstrap/migrate."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md: "created fallback wording, and log.md has no writer."
  src/coga/resources/templates/coga/bootstrap/migrate-step-scripts/ticket.py: "Publisher guard for the merged log."
  src/coga/resources/templates/coga/bootstrap/migrate/ticket.md: "Document the three new steps."
  src/coga/resources/templates/coga/bootstrap/migrate/ticket.py: "The three new steps and the generalized Change."
  src/coga/resources/templates/coga/bootstrap/usage/ticket.py: "Help string no longer names coga/log.md."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/ticket_git.py: "Publisher guard in publish_ticket and _commit_on_base."
  src/coga/resources/templates/coga/log.md: "Deleted scaffold."
  src/coga/resources/templates/coga/recurring/dream/validate-drift/run.py: "Classify legacy-shared-log."
  src/coga/validate.py: "legacy-shared-log warning."
  tests/required_package_resources.txt: "Drop the deleted scaffold."
  tests/test_init.py: "Fresh init has no log.md and no warning."
  tests/test_migrate.py: "Log migration, conflict, validate and seeded-fixture tests."
  tests/test_migrate_recurring_state.py: "New hint text."
  tests/test_migrate_step_scripts.py: "A base without log.md is not given one."
  tests/test_packaging.py: "Drop coga/log.md counterpart entries."
  tests/test_ticket_enter_exit.py: "Publisher guard test."
  tests/test_trim_log.py: "New hint text."
review:
  reviewer: "codex"
  kind: "independent"
  status: "passed"
  head: "cc1322836af51b05291b5cfa6a6f9678c940394f"
  base: "7d70555abca76b62d09618423c6d09c8689664d5"
  detail: "Codex reviewed Claude's implementation independently, reproduced the findings through the CLI, then authored and reviewed the corrective commit. No separate reviewer examined that corrective commit. Reviewed the final base-to-head diff including publisher guards, validation, migration ordering and failure paths. All reproduced findings are resolved."
checks:
  - command: "PYTHONPATH=\"$PWD/src\" .venv/bin/python -m pytest -q -p no:cacheprovider"
    status: "passed"
    head: "cc1322836af51b05291b5cfa6a6f9678c940394f"
    base: "7d70555abca76b62d09618423c6d09c8689664d5"
    detail: "3148 passed, 27 skipped in 258.41 seconds on Pop!_OS 24.04, Linux 7.2.15, Python 3.12.12. Includes CLI regression coverage for each corrected failure."
  - command: "python -m coga.cli launch bootstrap/migrate -- --apply"
    status: "passed"
    head: "cc1322836af51b05291b5cfa6a6f9678c940394f"
    base: "7d70555abca76b62d09618423c6d09c8689664d5"
    detail: "Ran twice on a disposable copy of this repo with the checked-out package. Verified 111 byte-preserving one-line inserts and deletion of the log. All 134 creation times were identical, repeat printed Nothing to do., and validation dropped the legacy-shared-log warning."
  - command: "PYTHONPATH=\"$PWD/src\" .venv/bin/python -m coga.cli validate --json"
    status: "failed"
    head: "cc1322836af51b05291b5cfa6a6f9678c940394f"
    base: "7d70555abca76b62d09618423c6d09c8689664d5"
    detail: "Exit 1 with five existing errors for idle-repo-issue (four bad-shape and one missing-step-instructions). The unmigrated checkout emitted the expected legacy-shared-log warning. The same five errors remained on the migrated copy."
```

## Handoff

- Remaining per owner decision 5, after peer review and PR: merge the PR
  without waiting, then on a clean `main` run
  `coga launch bootstrap/migrate -- --apply` with the merged package, commit
  `Migrate: backfill created, seed ledgers, drop coga/log.md` to `main`,
  push, and record its OID plus "no `legacy-shared-log`" from
  `coga validate --json` here.
- This checkout's `coga/log.md` has 2 unpublished appended lines (working
  tree). They are lost on migration (accepted).

## Peer review corrections

The owner approved the corrections after Codex reproduced the failures through the CLI.
Commit `cc1322836` skips disabled templates, blank existing periods, mismatched
ledger entries and unresolvable job names. It reports malformed log lines and
allows validation to report the upgrade warning even with invalid UTF-8 in the
ledger. The full branch diff excludes ticket state. The group README is still
a working-tree edit for session publication to the base.
