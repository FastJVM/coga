---
title: 5 Migrate existing tickets and the audit log
status: active
owner: nicktoper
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
step: 3 (review-design)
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
history only. Before the delete, the migration keeps the two facts that are
still correctness state: each ticket's creation time and each recurring
template's serviced period. There is no split into `events.log`, no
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
- megalaunch order and `coga status --order-by created` are unchanged by the
  migration;
- no recurring template re-fires a serviced period;
- this repo validates without the new warning after its own migration
  commit;
- the suite passes.

Consequence the owner accepted: after the migration, `coga show`,
`coga usage`, phone-home movement counts and the `coga status` "updated"
column only see events in `events.log`, session and retired logs. Events
from before the upgrade are gone from these reports.

### Acceptance criteria

**Command and steps** (`src/coga/resources/templates/coga/bootstrap/migrate/ticket.py`)

- [ ] `STEPS` gains three steps after `tickets-to-directories`, in this order:
      `created-backfill`, `recurring-ledger`, `drop-shared-log`. The contract
      stays the same: report by default, `--apply` performs, every step plans
      before any step applies, and a conflict in any step refuses the whole
      run (exit 1, nothing written).
- [ ] **created-backfill.** For every ticket in the tasks tree that has no
      `created:` key, parked `_`-prefixed trees and loose file-form tickets
      included, the step inserts `created: <YYYY-MM-DD HH:MM>`. The value is
      `logfile.first_activity_map(cfg)[ref]` formatted with
      `ticket.CREATED_FORMAT`: the earliest parseable line of any kind for
      the ref, the same value `service_order.creation_times` falls back to
      today. The backfill therefore changes no rank.
      - The step inserts one line and leaves every other byte of the file
        unchanged.
      - A ref with no log line is left alone and listed as a note. It sorts
        as it does today with no age.
      - A ticket with an invalid `created:` value (`parse_created` returns
        None) is not touched and is listed as a conflict, because
        `coga validate` already reports it as `invalid-created`.
      - A ticket whose frontmatter does not parse is a conflict.
      - Recurring templates under `coga/recurring/` are not tasks and are
        skipped.
- [ ] **recurring-ledger.** It reads `created|reused recurring/<name> for
      <period>` lines from `coga/log.md` through `logfile.iter_log_messages`.
      For each template it writes the greatest valid period into the
      template's `## Recurring` / `serviced_period:` with
      `recurring_state.write_serviced_period`, using the same rules as
      `coga_edge.migrate_recurring_state.migrate_repo`:
      - It never lowers an existing value. "Already at" prints nothing.
      - An invalid name, an unresolvable template, or a disabled template
        without state is a note and is skipped.
      - A package-backed job's carrier is seeded from the package ticket.
      - Two cases are **conflicts**, because deleting the log would destroy
        the only record and the sweep would re-fire the period: a template
        with only malformed ledger lines and no `serviced_period:`, and a
        malformed existing `serviced_period:`.
      - It does not delete finished run tickets. That half of
        `migrate_recurring_state` stays with simplify/9.
- [ ] **drop-shared-log.** When `coga/log.md` exists as a regular file
      (tracked or not, clean or dirty), it is deleted. A symlink or a
      non-file at that path is a conflict. The step uses no Git. Unpublished
      lines are dropped on purpose.
- [ ] Re-running after an interrupted `--apply` finishes the job. The
      backfill skips tickets that already have `created:`, the ledger is
      monotonic, and the delete runs last, so the inputs survive until
      everything else is written. A second run after a full apply prints
      `Nothing to do.` and exits 0.
- [ ] Output: each change prints one line. Examples: `created-backfill:
      would set created: 2026-06-24 21:56 in coga/tasks/x/ticket.md`,
      `recurring-ledger: would write serviced_period: 2026-W49 in <path>`,
      `drop-shared-log: would delete coga/log.md`. The closing hint says to
      stage with `git add -A <coga root>` instead of only the tasks dir.
- [ ] The packaged `bootstrap/migrate/ticket.md` documents the three steps,
      the drop decision ("its history stays in Git"), and when to run it.
      Run it in every checkout. In another checkout run it again after
      pulling. It is idempotent, and that checkout's leftover `coga/log.md`
      is deleted the same way.

**Nothing recreates the file**

- [ ] `coga init` no longer scaffolds `log.md`:
      - remove it from `commands/update.py` `FRESH_SCAFFOLDS`;
      - delete `src/coga/resources/templates/coga/log.md`;
      - update `tests/required_package_resources.txt` and the `coga/log.md`
        rows in `tests/test_packaging.py`.

      A fresh repo validates with no warning.
- [ ] Publishers never re-create a deleted shared log. In
      `src/coga_edge/ticket_git.py`, `publish_ticket` and `_commit_on_base`
      stage merged `log.md` lines only when the fetched parent tree has
      `<coga root>/log.md`. After the base migrates, a checkout that still
      has old lines publishes its ticket without them. Apply the same guard
      to any other `merged_log`/`merged_log_refs` caller that stages onto
      the base, such as `migrate_step_scripts._base_commit` or its
      simplify/2 successor. The guard is three lines per call site; ticket 6
      deletes the merge code.

**Adopter notice**

- [ ] `coga validate` reports a warning `legacy-shared-log` (task
      `(repo)`) whenever `os.path.lexists(log_path(cfg))`. The message says
      it is the retired shared audit log and names
      `coga launch bootstrap/migrate -- --apply`. It also says the history
      stays in Git. It is a warning, so `validate` still exits 0.
- [ ] `recurring.MIGRATION_HINT` names `coga launch bootstrap/migrate --
      --apply`. The unmigrated-ledger refusals in the sweep, named launch,
      validate and trim-log therefore point to the command that also
      removes the log.
- [ ] New `docs/release-notes/retired-shared-log.md` covers:
      - what is removed;
      - what is kept (`created:` and `serviced_period:`);
      - the command;
      - that it runs in every checkout, after upgrading to a version that
        has tickets 3 to 5;
      - that `show`, `usage` and `status` lose events from before the
        upgrade, which stay in Git history;
      - ticket branches (below).
      Link it from wherever the other release notes are indexed.

**Ticket branches and other checkouts (settled here)**

- [ ] No branch rewrite. A ticket branch cut before the migration still
      tracks `coga/log.md`. `git/ticket-enter` carries the base's absence
      of the file as a deletion (`git_carry.restore_carried_files` unlinks
      every carried path, then copies back only saved ones). The branch
      worktree shows ` D coga/log.md`. `git/ticket-exit` never commits it
      (`:(exclude)` of `log_rel`). A PR merge keeps main's deletion,
      because the branch never changed the file. Test: enter, exit and
      `run.py rebase` on a pre-migration branch after the base migrates.
      The file does not reappear on the base, and the PR diff does not
      contain it.
- [ ] Another checkout of the same repo with pending `coga/log.md` lines
      catches up through `ticket_git.fast_forward_base` and the recurring
      sweep's catch-up without a traceback. It may end with an untracked
      `coga/log.md`, which `validate` flags and a re-run of the migration
      deletes. Cover both catch-up paths with a test, or a
      documented fail-loud refusal if one path refuses. Plain `git pull`
      over a dirty `coga/log.md` is refused by Git itself. The release note
      gives the recovery: run the migration in that checkout first, which
      deletes the file, then pull. The deletions match, so the pull
      succeeds.

**Tests** (`tests/test_migrate.py`, extending ticket 1's)

- [ ] An old-layout fixture repo that has all of these:
      - a loose file-form ticket;
      - tickets without `created:`, one of them parked;
      - a ticket with an invalid `created:`;
      - a ref with no log lines;
      - ledger lines for an enabled local template and a package-backed job;
      - a CRLF line, an invalid-UTF-8 line and an unterminated last record
        in `coga/log.md`.

      Report mode prints the plan and changes nothing. `--apply` converts,
      backfills, seeds and deletes. The second run prints `Nothing to do.`
- [ ] Rank unchanged: `service_order.creation_times` returns the same map
      before and after apply on the fixture, so megalaunch and
      `--order-by created` order are unchanged. The backfilled ticket's diff
      is the one inserted line.
- [ ] The ledger is seeded: after apply, `recurring.serviced_period` returns
      the seeded period and `recurring.unmigrated_templates` is empty. A
      malformed-only template makes the run exit 1 and leaves `coga/log.md`
      in place.
- [ ] Interrupted apply: inject a failure in the ledger step after the
      backfill wrote. The re-run completes, and the result equals a clean
      run.
- [ ] Symlinked `coga/log.md`: conflict, nothing written.
- [ ] `validate` warns `legacy-shared-log` before and not after. A fresh
      `coga init` repo has no `log.md` and no warning.
- [ ] Publisher guard: a `publish_ticket` onto a base without `log.md`, from
      a checkout whose local `log.md` holds that ticket's lines, publishes
      no `log.md`.
- [ ] The ticket-branch and other-checkout cases above.

**This repo**

- [ ] After this PR merges, and after tickets 3 and 4 merge, the migration
      runs on a clean `main` of this repo. The result goes into one direct
      commit, `Migrate: backfill created, seed ledgers, drop coga/log.md`,
      pushed to `main`, like ticket 1's §0 rename. Ticket state never rides a
      ticket branch, so the migration cannot ship inside the PR. Record the
      report output, the commit OID and `coga validate --json` (with no
      `legacy-shared-log`) on the blackboard. Check that
      `coga status --order-by created` lists the same order before and
      after.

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

1. **Rebase first.** Tickets 3 (PR #1342) and 4 must be on `main` before
   implementation. Until ticket 4 lands, refless events still append to
   `coga/log.md` and would recreate it after the migration. simplify/2 (in
   review) moves `coga_edge`. Apply the publisher guard wherever its
   successors live.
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
     same frontmatter dict plus `created`, else it is a conflict.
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
6. **Validate.** Add `_check_legacy_shared_log(cfg)` next to
   `_check_retired_resources_dir` in `validate.validate_repo` (the function
   that builds `report.issues`) and return one `Issue(kind=
   "legacy-shared-log", task="(repo)", severity="warning")`. Change
   `recurring.MIGRATION_HINT`.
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
- The ticket text's step 4 (seed ledgers) has to happen in the same
  `--apply`, before the delete. Once the log is gone, `LegacyLedger` stops
  guarding and the sweep would re-fire serviced periods. That is why a
  malformed-only ledger is a conflict, not a note.

## Open Questions

1. **This repo's migration commit.** Ticket state never rides a ticket
   branch, so "run it on this repo in the same PR" becomes a direct commit
   to `main` right after this PR, and after tickets 3 and 4, merge. This
   follows ticket 1's §0 precedent. Who runs it: the agent in the `review`
   step at the owner's request, or the owner?
2. **Publisher guard now or in ticket 6?** The spec adds it here, because
   otherwise the first step exit from an unmigrated checkout re-creates
   `coga/log.md` on the base. Ticket 6 deletes the merge code anyway.
   Accept?
3. **Tickets with no log line and no `created:`.** They are left as they
   are, with no age, which is today's behavior. Once ticket 6 removes the
   log fallback, nothing would ever date them. An alternative is the ticket
   file's first Git commit date, which needs Git in the migration.
   Recommended: leave them, report them as notes.
4. **Unpublished lines.** `drop-shared-log` deletes a dirty `coga/log.md`
   with no warning about lines that were never pushed. Should report mode
   also print how many lines are not in `HEAD`? That would need Git, which
   `bootstrap/migrate` avoids today. Recommended: no. The drop is
   deliberate and Git history holds everything that was published.
5. **Validate after migration.** Should a live ticket with no `created:`
   warn once `coga/log.md` is gone? Recommended: not in this ticket.
   Ticket 6 decides together with the fallback.

## Evaluator review

**Revise before implementation.** The packaged command and step order fit the migration. The owner gate needs to settle the following before the shared log can be deleted safely.

### Must fix

1. **Keep the migration together through the public launch command.** Ticket 4’s “Hook” and “What is published” include ordinary script launches and changed `tasks/**`, but exclude `recurring/**` and `coga/log.md`. As specified, a normal `--apply` can push the ticket backfills alone before the operator stages the promised single migration commit. Even an ordinary report or a refused apply can trigger publication of pending edits. Agree on the migration’s session-exit behavior with ticket 4 and test the actual CLI against a bare remote in report, conflict and apply modes. Name who makes the full post-merge commit and records its receipts at the final owner gate.
2. **Define what can safely be read before deletion.** In `src/coga/logfile.py`, both `first_activity_map` and `iter_log_messages` decode the entire file as UTF-8. A one-bad-byte probe raised `UnicodeDecodeError` in both, including when consuming the iterator. Both also treat an OS read error as empty history. Using them unchanged cannot satisfy the corrupt-line fixture and can authorize deletion without reading the source. Preflight file type and readability before either scan, define how an undecodable record contributes a ref/time/period, and test valid ledger and creation records on both sides plus an unreadable source. Use the same decoding rule for the before/after ordering oracle.
3. **Separate absent templates from repairable resolution failures.** `recurring.resolve_template_source` returns an error for unreadable/invalid job selection, and `template_source_for_selection` also reports ambiguous active and parked state. The reference `migrate_repo` can skip these because it leaves the log in place. If this migration skips them and deletes the log, repairing the config can re-enable a job whose only serviced-period record is gone. Specify the conflicts that retain the file, test a repaired job against its original period, and bound the no-refire guarantee for intentionally skipped disabled jobs that are enabled later.
4. **Settle the inactivity gate as a behavioral consequence.** `recurring_activity.check_activity` feeds `recurring_runner`, which gates ordinary jobs. With the default 14-day window, a probe changed from inactive to active when the only old human event disappeared. A seeded ledger guards the same period but permits a later due period to run. Decide whether to preserve inactivity or accept the change in scheduling, then cover it in the release note and a before/after sweep case.
5. **Give stale checkouts a tested recovery that preserves correctness state.** In a two-checkout Git probe, deleting the log and making the identical one-line ticket backfill locally and upstream still made `git pull --ff-only` exit 1 on `ticket.md`. A new carrier can also occupy an incoming path. Separately, ticket 3’s `ticket_git._stage_ticket_tree` stages the local ticket body. A stale publisher with matching event history can overwrite the base’s new `created:` even with the proposed shared-log guard. Test a real remote migration with a ticket and carrier, a local-only later ledger period and a stale ticket publish. Specify how to reconcile or refuse while retaining the base’s creation time and the greatest serviced period. `recurring_checkout._plan_carry` already explicitly refuses incoming removal of a locally modified log.
6. **Cover linked ticket paths in the ordering promise.** `tasks.list_tasks` follows directory links, while `bootstrap/migrate._tree_files` skips linked directories. A discovered ticket in a linked group can get its age from this workspace’s log and lose it on deletion. A directory-form `ticket.md` symlink also passes `is_file()`; an atomic replacement would replace the link itself. Define the conflict or owning-workspace recovery before deletion, and test that links and their targets survive.
7. **Make the fixture expectations executable.** The proposed success fixture contains an invalid `created:`, which must refuse the entire run. `tasks.list_tasks` also refuses a loose ticket before a normal status/megalaunch baseline can be taken. Split the refusal fixture from the success fixture (or explicitly repair and retry), and take the ordering baseline on discoverable tickets or supply explicit `TaskRef` objects. Include CRLF in a ticket as well as the log and compare original bytes around the insertion. `Ticket.read` uses text-mode newline translation.
8. **Place the adopter warning before layout validation.** The entry point in `src/coga/validate.py` is `run`, and `Issue` uses severity `warn`. It returns early on `TaskLayoutError`, before `_check_retired_resources_dir`. Test that an old-layout repo reports both the existing layout error and the new warning. Exit 0 applies when there are no errors. Account for the existing recurring-ledger reader when validating a damaged log.

### Recommendations

- Say explicitly in the command help and release note that Git retains committed records and unpublished lines are permanently discarded. This matters for the supported untracked-file case, where Git may have no history at all.
- Publish the group README update on the base and fix the history link in `docs/README.md`. The frozen workflow’s `git/ticket-exit.commit_code` excludes all of `coga/tasks/**`, so the group README in the same-PR checklist cannot ride its normal code handoff.
