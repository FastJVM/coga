---
title: 9-Delete the one-shot migrations after migrating every repo
status: blocked
owner: nicktoper
created: 2026-12-07 11:54
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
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
step: 1 (implement)
agent: claude
---

## Description

simplify/2 (done) moved three one-shot migrations into packaged command
tickets: `bootstrap/migrate-step-scripts`, `bootstrap/migrate-in-progress` and
`bootstrap/migrate-recurring-state`. Each ticket says it is "kept until every
repo has run it". simplify/13 adds a bridge until 2027-01-31: Coga
auto-runs the migrations in old-format repos. **Do not launch this ticket
before 2027-01-31, or before simplify/13 is done.** The owner moved the
date from 2027-03-09 to 2027-01-31 on 2026-12-17; that change shipped
separately in https://github.com/FastJVM/coga/pull/1373 (branch
`coga/shorten-format-bridge-to-2027-01-31`). After that date it
deletes the three tickets and the simplify/13 bridge. That includes their
tests and every piece of code or documentation that exists only to detect
unmigrated state and point at them.

simplify/11 (2026-12-10) added a fourth one-shot migration,
`bootstrap/migrate-removed-statuses` (`draft` → `active`, `paused` →
`blocked`), and wired it into the simplify/13 bridge. Delete it with the
other three: its ticket directory, `tests/test_migrate_removed_statuses.py`,
its bridge detection and the `draft`/`paused` command hint on
`invalid-status`. Add it to the `rg` pattern below.

Done means: the three ticket directories and their tests are gone. `coga
validate` no longer emits `stale-workflow`, the `in_progress` hint on
`invalid-status`, or the legacy-ledger `bad-recurring-state` refusal.
The legacy `git/open-branch` skill is deleted as well (owner decision,
2026-12-09). `rg -n "migrate-step-scripts|migrate-in-progress|migrate-recurring-state|open-branch"
src/ tests/ docs/contexts AGENTS.md` finds nothing except the new
release note. `python -m pytest` and `coga validate --json` pass. The
change merges through the PR.

The owner's open question (2026-12-07) is decided here: the "one-time
recurring task" does **not** belong in this ticket. It is simplify/12, with
simplify/13 as the concrete bridge. This ticket deletes code. See *Out of
scope*.

## Context

### Precondition: active repos migrated, bridge expired

The owner decided (2026-12-09) that only three repos are actively
maintained. Each must be fully migrated before this ticket launches:

- [x] coga (this repo; `coga validate` showed none of the three issue kinds on 2026-12-09)
- [x] magicator (report on 2026-12-09: nothing to migrate)
- [ ] solarmonero: 6 tickets need the step-scripts rewrite, which is
      refused until branches are reconciled; the other two migrations
      have nothing to do

The owner runs `coga launch bootstrap/migrate-step-scripts -- --apply` in
solarmonero; an agent may not launch it or write to that repo without a
grant. Every other repo is left to the simplify/13 bridge until 2027-01-31.
patents and admin are Zach's, coga-installed is a clone of coga, and
case-report, multiply, tablet, thinkpick and demo-hackathon are inactive.
A repo still in the old format after this ships loses its fail-loud
guards: an `open-branch` frozen workflow just stops publishing state, an
`in_progress` ticket gets a bare `invalid-status` error, and an unmigrated
recurring template re-fires a period that has already been serviced. The
owner accepts that cost after the bridge period.

The implement step starts by checking the date, simplify/13's status and
this list. If any check fails, it asks the owner and deletes nothing.

### What to delete (inventory on 2026-12-09; re-grep before trusting it)

The simplify/13 bridge: its auto-run and refusal code in launch and the
recurring sweep, its tests, and its doc and release-note text. Re-read
simplify/13's final PR for the exact list.

Packaged tickets and tests:
- `src/coga/resources/templates/coga/bootstrap/{migrate-step-scripts,migrate-in-progress,migrate-removed-statuses,migrate-recurring-state}/`
- `tests/test_migrate_step_scripts.py`, `tests/test_migrate_in_progress.py`,
  `tests/test_migrate_removed_statuses.py`, `tests/test_migrate_recurring_state.py`
- Tests that exercise the removed guards: the stale-workflow tests in
  `tests/test_validate.py`, the legacy-ledger tests in
  `tests/test_recurring.py`, and the ledger refusal test in
  `tests/test_trim_log.py`. (`test_recurring.py` also has an unrelated
  template named `stale-workflow`. Leave it.)
- Seeded fixture: `tests/fixtures/seeded-repo/coga/recurring/trim-log/ticket.py`
  is a copy of the packaged one and imports `unmigrated_templates`. Update
  it the same way.
- Their entries in `tests/packaged_code.py`, `tests/test_edge_distribution.py`,
  `tests/test_packaging.py` and `tests/required_package_resources.txt`. Also
  drop the `bootstrap/migrate-step-scripts` exception from the packaged-import
  guard. That guard lets it import `git/_lib`; the exception lives in
  `tests/test_edge_distribution.py` and
  `docs/contexts/coga-dev/microkernel/SKILL.md` (not in AGENTS.md).

Validate remediations (`src/coga/validate.py`):
- `stale-workflow`: the whole check that emits it (it reads
  `STEP_SCRIPT_KEYS` and looks for an `open-branch` step) plus
  `MIGRATE_STEP_SCRIPTS_HINT` (`validate._check_pre_step_script_snapshot`).
  Delete the check; do not keep it with a new message. Its second branch also
  warns when a workflow definition gains `enter:`/`exit:` after a live
  ticket froze. That is general drift, not only migration. The owner
  accepted losing that warning (2026-12-09).
- `invalid-status`: keep the kind. Only the `in_progress` suffix that
  points at `coga/lifecycle` goes.
- Recurring state: in `recurring.py`, delete the legacy-ledger block
  (`LegacyLedger`, `MIGRATION_HINT`, `unmigrated_message`,
  `unmigrated_templates`, and their `__all__` entries). Also delete their
  consumers: the sweep and named launch in `recurring.py`, the
  `serviced_period(..., legacy)` call in `validate.py`, and the refusal in
  `recurring/trim-log/ticket.py`. Fix `serviced_period`'s signature and
  `logfile.iter_log_messages`'s docstring to match. A template with no
  `## Recurring` section then just means "never serviced".
  `_legacy_single_file_templates` is unrelated; keep it.
- Dream: `bootstrap/skills/bootstrap/dream/tasks/validate-drift/run.py`
  classifies `stale-workflow`. Remove that branch.

Docs that point at the migrations (package paths are under
`src/coga/resources/templates/coga/bootstrap/`):
- `contexts/coga/lifecycle/SKILL.md` (the `in_progress` paragraph),
  `contexts/coga/git/SKILL.md` (the paragraph on tickets frozen before step
  scripts), and `contexts/coga/recurring/SKILL.md` (the migration commands).
- The `## open-branch` section in `workflows/code/{with-review,
  with-self-review,design-then-implement,agent-merge}.md` and
  `workflows/docs/with-review.md`. Workflow sections are composed by step
  name, so check that no live frozen snapshot in this repo still has an
  `open-branch` step before you drop them. The seeded fixture still has
  one: `tests/fixtures/seeded-repo/coga/workflows/code/with-review.md` and
  `tasks/auto/triage-inbound-email/ticket.md` (`step: 1 (open-branch)`).
  Rewrite them to current `enter:`/`exit:` snapshots.
- `docs/contexts/coga-dev/codebase/SKILL.md`,
  `docs/contexts/coga-dev/microkernel/SKILL.md` and
  `docs/contexts/coga-dev/internals/recurring-admission/SKILL.md`
  (`LegacyLedger`).
- The `git/open-branch` skill
  (`skills/git/open-branch/{SKILL.md,run.py}`), its tests in
  `tests/test_open_pr.py`, and its entries in
  `tests/required_package_resources.txt` and `tests/test_edge_distribution.py`.
  Also the sentence in `contexts/coga/git/SKILL.md` about an older workflow
  with a `git/open-branch` step, and the mention in
  `docs/contexts/coga-dev/codebase/gotchas/SKILL.md`.
- Add a release note under `docs/release-notes/`. It should say the
  migrations are gone and name the last commit that still ships them, for
  any repo that missed them.

### Keep

- `bootstrap/migrate` (tickets-to-directories, `tasks.MIGRATE_COMMAND`) is a
  permanent, ordered migration command, not one of the three. Leave it and
  its references alone.
- simplify/11 (migrating draft and paused tickets to the new statuses) may
  add another one-shot migration. It is not in this ticket's scope to delete.

### Out of scope: one-time recurring task

This is the owner's idea: a packaged job that runs once in each repo after
an upgrade and then retires, so a migration reaches every repo without a
manual launch. It goes to its own ticket,
simplify/12-run-packaged-one-time-jobs-once-per-repo-after. Starting points:
`bootstrap/migrate` already runs an ordered list of idempotent steps.
Recurring already records "serviced" per job in the template's
`## Recurring` / `serviced_period:` field, so a once-only job could record
completion the same way (or in a committed marker). That ticket should also
decide how a repo that skips several releases catches up.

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

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/simplify-9-delete-the-one-shot-migrations-after-
base: main
remote: origin

## Production notes

Migration run (2026-12-09, authoring session): report mode only, with the
owner's go-ahead.
- Side effect: `coga launch` session-exit in magicator (fc0135f52) and
  solarmonero (eb1ce73e) committed and pushed pending Coga state to
  origin/main. The owner should review it.
- The owner then narrowed the scope to coga, magicator and solarmonero
  (see Context). Config fixes in the other repos were not made.
- No `--apply` has been run anywhere.

## Precondition check (2026-12-17, implement step)

Nothing deleted. Checks failed:
- Date: 2026-12-17 is before the bridge expiry.
- solarmonero: still needs the owner's
  `coga launch bootstrap/migrate-step-scripts -- --apply` (6 tickets).
- simplify/13 and simplify/11: done (pass).

Owner decision (2026-12-17): shorten the bridge to 2027-01-31 and block this
ticket until then. The date change is PR
https://github.com/FastJVM/coga/pull/1373 (string-only: `REMOVE_AFTER`,
topics, release notes, comments; pytest 3195 passed / 27 skipped; validate
66 pre-existing issues, unchanged). The bridge has no runtime timer: it
ends only when this ticket deletes it. On resume: confirm #1373 merged,
re-run the three checks, then re-grep the inventory (dates now read
2027-01-31).

---

## Blockers

- [ ] [2026-12-17 21:33] [agent:claude] id=20261217T213330 Wait until 2027-01-31 (bridge expiry, shortened in PR #1373). Before resuming: merge #1373 and run 'coga launch bootstrap/migrate-step-scripts -- --apply' in solarmonero (6 tickets).

---

## Blocker reminders

- aa5ac949451c last_reminded: 2026-12-18 10:17
