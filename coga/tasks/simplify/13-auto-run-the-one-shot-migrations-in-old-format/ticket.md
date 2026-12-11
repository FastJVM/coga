---
title: 13-Auto-run the one-shot migrations in old-format repos until 2027-03-09
status: done
owner: nicktoper
created: 2026-12-09 20:58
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
agent: claude
---

## Description

Several repositories still have tickets or recurring state from before Coga's
current formats. The active ones (coga, solarmonero, magicator) should
migrate on their next recurring sweep and continue. The others (patents and
admin, owned by Zach, and the inactive case-report, multiply, tablet,
thinkpick and demo-hackathon) must not be migrated while inactive. When
someone acts on one again, Coga asks before migrating. The step-script
migration can rewrite published branches, so the operator remains
responsible for starting it.

### Owner decisions (2026-12-09, implement step)

These override any conflicting criterion below.

- **Sweep.** A sweep in an active repo applies both local migrations and
  continues. A sweep in an old-format repo that `check_activity()` reports
  inactive migrates nothing, prints one notice naming the bootstrap
  commands, and skips the sweep. It runs no job, records no outcome and
  publishes nothing.
- **Ordinary launch.** On old format, an ordinary outermost launch asks
  `migrate now? [y/N]` when stdin is a TTY. Yes applies the migrations
  through the same publication boundary. No, or a non-interactive session,
  refuses with the exact bootstrap commands. A launch never auto-applies
  silently.
- **Checkout refusals before detection** keep today's publication
  behavior. The bridge suppresses session-exit publication only for its own
  refusals and failures.
- **Rejected migration push.** Keep the commit at
  `refs/coga/migration/pending`, then restore the worktree and index to
  their pre-apply bytes. The next invocation detects the legacy state again
  and re-runs the workers, producing one fresh commit. Success deletes the
  ref.
- **Linked targets.** If any migration target (a ticket rewritten, or a run
  directory deleted) resolves through a symlink, refuse the whole
  invocation before any write. Name the path and the manual command.

### Acceptance criteria

- [ ] On an ordinary outermost task launch, **any live stale frozen workflow
  in the repo** refuses the entire launch. The same rule refuses the entire
  sweep before the first run. Name an offending ref and print the exact
  command `coga launch bootstrap/migrate-step-scripts`. Cover an old
  `open-branch` step and a frozen workflow whose current definition declares
  step scripts. Ignore terminal tickets, workflows without either indicator,
  and snapshots already carrying an enter or exit key. Validation keeps its
  existing warning. This repo-wide refusal is the owner's design decision.
- [ ] Refusal takes precedence over both automatic conversions. In a mixed
  fixture, the command exits nonzero, spawns no migration or agent, creates
  no run, and writes no migration or session state. In a real Git fixture
  with pending unrelated ticket edits, the remote base OID, local ticket
  bytes and staged changes are identical before and after CLI exit. Use
  an untracked unrelated ticket on the sweep path so its existing checkout
  preparation admits the fixture.
- [ ] In two independent copies of a legacy fixture, run an ordinary launch
  in one and a sweep in the other. Each invokes only the matching packaged
  workers with `--apply`, shows their reports, and continues in the same
  invocation. A real script target observes its new `active` status and
  original step. A normal sweep sees the greatest valid serviced period
  before scheduling and does not re-fire it. Exercise each condition alone
  as well as both together.
- [ ] The status change preserves ticket text and adds one migration event
  to each affected live ticket's `events.log`. The shared legacy ledger
  `coga/log.md` is input. Recurring conversion preserves a higher existing
  cursor, creates a package-backed carrier when needed, removes eligible
  done run directories and retires their logs, and leaves open runs and
  pending exit handoffs in place. Continue to use the packaged workers'
  existing selection and reporting rules.
- [ ] With a publication remote, each entry path lands one dedicated base
  commit for the completed conversions **before** normal work. Assert its
  parent, paths and bytes on a bare remote, including ignored audit logs,
  carrier additions, run removals and retired logs. A dirty migration
  checkout or an off-base checkout refuses before applying. No migration
  push includes pending edits, staged code or unrelated local commits.
  Exercise a worker that fails after a write and a rejected push. Both
  stop admission, identify recovery and bypass both end-of-command
  publishers. Retrying after recovery produces no duplicate audit or run.
- [ ] Exempt every bootstrap target, including the three manual commands,
  and the read-only launch path. Prompt inspection also remains side-effect
  free with respect to this bridge. Nested launches, per-period and
  delegated launches do not repeat detection. Each admitted repository in
  a multi-repo sweep gets one check, including when the parent shares its
  root. A second launch or sweep on migrated state has no migration
  subprocess, bridge-initiated Git probe, bridge output, or migration
  commit.
- [ ] Update the three shipped topics and add a release note. Name
  simplify/9 and **2027-03-09** at the bridge entry point. Keep it active
  until the deletion ships. Verify with `python -m pytest` and
  `coga validate --json`, record the Linux receipts, and merge through
  the ticket's PR workflow.

### Proposed shape

1. Share one temporary admission function between ordinary task launch and
   the recurring runner. On launch, check after resolving the task and
   before reading its status for validation, auto-activation, delegation,
   scripts or agent dispatch. Use the outer-process ownership computed
   when the CLI starts its session. Only the ordinary entry path opts in.
   On a sweep, honor the existing owner and checkout preparation gates,
   then check before scanning, recording outcomes or entering the runner's
   publication/autofix block. Use the same point for a named recurring
   launch. The multi-repo parent selects the checkout and the child checks
   it. A sweep owns its check even when the child inherits that root's
   session identity.
2. Bound the extra cost on the current format. Walk discoverable tasks
   once for the bridge, read each ticket at most once, and reuse the
   validator's stale predicate with a per-pass cache of definition lookups
   by workflow name. Only a live frozen mapping lacking both script keys
   can need a lookup. Collect exact parsed `status == "in_progress"`
   during that pass. Use the template selection and missing-state rules of
   `unmigrated_templates()`. Share one lazy ledger with the normal sweep
   so all templates together need at most one full legacy-log read when
   state is missing, zero when every relevant template already has state.
   Check counts with spies. Fresh reads after an actual conversion are
   necessary before admitting work. No date, durable marker or full
   `coga validate` run belongs on this path.
3. Refuse stale workflows first. For the two auto-apply conditions,
   resolve the installed package paths, invoke each required `ticket.py`
   directly using the current Python and the selected Coga root as cwd,
   and forward stdout, stderr and failures. Run status conversion first so
   both workers see current run statuses. The only migration argv is
   `--apply`. The shared hook and predicates belong in core. Git work
   belongs beside the packaged Git scripts, and conversion logic stays in
   the existing workers. No new command or recipe is needed.
4. Use the current checkout holding ticket state. Only after a positive
   detection, verify the Git base using the recurring checkout rules.
   An off-base or detached HEAD gets instructions to retry from the base.
   Require a clean index and worktree for automatic Git migration, including
   pending ticket logs and untracked/ignored content that a run deletion
   could consume. Ordinary ignored machine config is expected. If there is
   a remote, require the local base at the fetched remote tip. Report how
   to update or reconcile a different tip before retrying. This guard
   trades automatic handling of dirty checkouts for protection against
   publishing or deleting someone else's work. Keep the current-format
   launch path free of this Git work.
5. Give launch and sweep the same publication boundary. Have the workers
   identify the exact paths they change, including log retirement and
   deleted run contents, for example through a private manifest in launch
   scratch. Avoid scraping prose. Stage only those changes against the
   verified base, using an isolated index and the existing Git/log
   accounting conventions. Push the resulting commit to that base with
   an ordinary fast-forward push. Bind the staged tree to the base OID
   checked before apply. If the remote advances during migration, stop
   and report the race. Never publish the caller's index or
   ahead commits. Catch up the local base before resuming. In a local-only
   Git repo with an established base, make the same local commit and report
   that there is no remote. Outside Git, apply locally and report that
   result. An unborn Git base has no committed state to migrate automatically.
6. Keep admission and its publication failure distinguishable through the
   outer CLI's `finally`, including recipe exit-code translation and
   `recurring --all` in a participating repo. Suppress the broad session
   exit on a bridge refusal, failure or interrupt before admission. A
   worker failure must leave no partial commit or push. Preserve the
   pre-apply state for retry, or identify the exact changed paths and
   recovery action if restoration fails. On push rejection retain the
   migration result for explicit retry, name its commit and destination,
   and stop. On a post-push local failure report the published OID and
   local recovery separately. A successful handoff resumes ordinary
   launch/session or sweep publication for the work that follows.
7. Use subprocess-level CLI tests with a disposable checkout and bare
   remote for both successful publication and refusal. Assert remote tree
   contents and base OIDs after the entire command returns. Use focused
   tests for detection budget, eligibility, hook ordering, local-only
   behavior, and failure propagation.

### Out of scope

Directly operating on the named repos, migrating code branches automatically,
running a worker with `--all`, changing the semantics of the three explicit
migration commands, building simplify/12's general one-time jobs mechanism,
or deleting the bridge or workers. simplify/9 owns removal after 2027-03-09.

## Context

- In `src/coga/launch.py`, `launch()` dispatches read-only scripts before
  `_launch()`. `_LaunchInvocation._prepare_target()` resolves the ref,
  checks recurring authority and validates status before routing a delegated
  run. `launch_recurring_period()` and `launch_with_before_spawn()` also
  enter `_launch()`. Preserve the recurring owner gate before a direct
  recurring-ticket launch can apply a migration.
- In `src/coga/cli.py`, `_run_with_session()` retains the ownership result
  from `src/coga/session.py`, `begin_session()`, and calls
  `run_session_exit()` in a finally block. `begin_session()` sets the root
  environment variable, so re-calling `is_outermost()` inside launch would
  misclassify the session owner. A refusal exit code alone cannot prevent
  publication. On 2026-12-09 manual report launches in magicator and
  solarmonero published unrelated pending tickets.
- In `src/coga/recurring_runner.py`, `run_recurring_scan()` prepares the
  checkout before `scan_due()` and runs `_publish_recurring_state()` in
  its finally block. `run_recurring_named()` has the parallel named-job
  boundary. `_run_repo_recurring()` starts a per-repo CLI recipe child
  after the multi-repo parent's checkout preparation. In
  `src/coga/recurring_checkout.py`, `prepare_checkout()` permits some
  pending logs, blackboards and untracked files. Its success alone does
  not establish a clean migration checkout.
- In `src/coga/validate.py`, `_check_pre_step_script_snapshot()` returns a
  warning for the two stale shapes. Extract its predicate for reuse and
  retain validation's severity. In `src/coga/tasks.py`, `list_tasks()`
  supplies the workers' discovery scope, excluding parked directories.
  In `src/coga/recurring.py`, `unmigrated_templates()` and `scan_due()`
  each currently construct their own `LegacyLedger`; its `refs` property
  reads the shared log lazily.
- Under `src/coga/resources/templates/coga/bootstrap/`,
  `migrate-in-progress/ticket.py`, `main()`, calls `append_log()` after a
  successful rewrite. In `src/coga/logfile.py`, `_log_target()` directs that
  event to the live ticket. `migrate-recurring-state/ticket.py`,
  `migrate_repo()`, migrates ledger periods and calls `_migrate_runs()`.
  In `src/coga/delete_task.py`, `run_delete_task()` retires logs before
  removing a run directory. `migrate-step-scripts/ticket.py`, `main()`,
  can publish both the base and rewritten code branches. In
  `src/coga/paths.py`, `bootstrap_path()` resolves the packaged workers.
- The package owns the user topics under
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/`. Update
  `lifecycle/SKILL.md` for status and audit, `recurring/SKILL.md` for
  ledger conversion and run retirement, and `git/SKILL.md` for the refusal
  and publication rules. Add the operator-facing note under
  `docs/release-notes/`. The temporary exception to fail-loud detection
  is deliberate. See `docs/contexts/coga-dev/principles/SKILL.md` and
  `docs/contexts/coga-dev/microkernel/SKILL.md`.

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
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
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

The recurring runner writes delegate on recurring run tickets. It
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

## Design handoff

The owner chose repo-wide refusal for stale frozen workflows on 2026-12-09.
Check that refusal before either automatic apply. Both entry paths use the
same migration-only commit on a clean base. The status worker's docstring
predates split logs. Its live-ticket event is the receipt to verify, and the
legacy ledger stays available as input.

Design verification: `coga validate --json` exited 0 with 70 warnings,
none on this ticket. The ticket branch and live remote base both pointed
to `1af0794c51011123cf2844c219a465b493f007da` before handoff.

## Dev

pr: https://github.com/FastJVM/coga/pull/1348
branch: coga/simplify-13-auto-run-the-one-shot-migrations-in-
base: main
remote: origin
reviewed: b73ca92ebd6ca3b635c0dcd8600fb49c9f97b91f

## Evaluator review

Resolve the following before implementation. The repo-wide stale-workflow rule, the two worker entry points and the owner gate match the current code and frozen workflow.

### Must fix

1. **Define publication on a checkout refusal that precedes detection.** With a committed `in_progress` ticket and an unrelated modified tracked ticket, I ran the current outermost `coga recurring` against a disposable bare remote. It exited 2, created no period, and pushed the unrelated edit to the remote base. In `src/coga/recurring_runner.py`, `_prepare_checkout()` can return before the proposed hook. In `src/coga/cli.py`, `_run_with_session()` still runs the session exit. The specified untracked fixture tests the later refusal only. Decide whether checkout refusal suppresses publication even when the format is still unknown, and add a CLI assertion for the tracked-edit case on the chosen contract. Cover the participating parent of `recurring --all` as well.
2. **Define what a second invocation sees after a rejected migration push.** If the workers' converted bytes remain in the checkout, both detection predicates can become false while the remote still holds the legacy state. A fresh launch could then dispatch work and publish only part of the conversion through ordinary session exit, which omits recurring carriers (`coga/git`, “Session publish”). Keeping the commit OID alone does not settle this. Specify the worktree, index and recovery ref after rejection. One option is to retain the commit at a recovery ref and restore the original bytes before returning. Test an immediate ordinary retry while the remote is still rejecting pushes, followed by successful recovery and a single migration commit.
3. **Decide whether migration wakes an inactive repository.** In a disposable fixture, `check_activity()` reported inactive before the real packaged status worker ran and active immediately afterwards. The worker appends a present-day event to an ordinary ticket. In `src/coga/recurring_activity.py`, `check_activity()` counts that ref even when the actor is `system`. A due job with `run_when_inactive: false` can therefore run in one of the inactive repos named in the description. State the intended result for the converting sweep and the following sweep, and test it with an otherwise-due job. Sampling activity before conversion only settles the first sweep.
4. **Bound worker writes to the selected checkout before apply.** In `src/coga/tasks.py`, `list_tasks()` follows directory links and accepts a linked `ticket.md`. In `bootstrap/migrate-in-progress/ticket.py`, `main()` resolves the path before rewriting it. A clean index can therefore describe a link while the worker changes a file outside the checkout. `src/coga/logfile.py::ticket_dir_for_ref()` also declines linked ticket paths, so their event would go to the session log. Require automatic admission to refuse migration targets that would write through such a link before either worker writes. A disposable linked-ticket fixture can assert that the target bytes and the remote stay unchanged.

### Verification notes

- Scope the ledger-read spy to legacy-period detection and scheduling. A normal non-forced sweep with idle detection enabled also reads `coga/log.md` through `logfile.last_activity_map()`. A whole-command assertion of zero reads on current-format state would measure that existing behavior too.
- The three spec subsections compose under `## Description`. The split between the shared gate, packaged workers and packaged Git scripts fits the microkernel rule. The frozen `code/design-then-implement` workflow routes this review to the owner.
- Linux baseline: `.venv/bin/python -m pytest -q tests/test_migrate_recurring_state.py tests/test_recurring_activity.py tests/test_recurring_enter_exit.py::test_sweep_refuses_a_modified_tracked_ticket` passed (14 tests). The two disposable probes above exercised current behavior. Full-suite and validation receipts belong to implementation.

## Peer review notes

Claude implemented the owner decisions in the Description. Codex independently
reviewed the original head `c8cf2c4f444aeab32e2d4e52841389e8ad42c913` and
reproduced three failures against disposable bare remotes. Publication and
rollback consumed concurrent edits, a forced sweep migrated an inactive repo,
and EOF at the prompt published a pending ticket. The original full Linux suite
passed (3,220 passed, 27 skipped).

The owner authorized corrections in the attended review. Codex committed them
as `037c9dcfdcd71cb1c6107e5163e8ddb8e6cc28ee`. Each worker now records
original and converted bytes for its actual targets before installing them.
The publisher stages those bytes against the verified base, preserves other
index entries, and retains a rejected commit. Recovery uses the recorded raw
bytes, including when Git normalizes line endings or the repo is outside Git.
The first manual script probe left its fixture ticket active and reached the
agent setup screen before termination. The completed probe and committed CLI
test close the fixture ticket in the script and exit successfully.

The published implementation commit is patch-identical to the rebased
implementation (`git range-diff` and `git cherry`). Merge
`b73ca92ebd6ca3b635c0dcd8600fb49c9f97b91f` retains both ancestries for
the normal fast-forward push. Its tree and the correction commit's tree
both equal `f6f4cb06713359c5abfe119b7e4cf78c709fac7b`.

## PR

```yaml
title: Auto-run the one-shot format migrations until 2027-03-09
author: claude
author_evidence: >-
  Claude Code implemented the bridge with the owner. Codex reproduced the
  review findings independently, then authored and verified the corrections
  in the attended peer-review session.
head: b73ca92ebd6ca3b635c0dcd8600fb49c9f97b91f
base: 6b06759c0d315df6f0b13ff428e80396b2a690ca
depth: deep
rationale: >-
  The bridge changes launch and sweep admission, publishes to the base, and
  owns rollback on failure. Inspect the worker receipts and publication boundary.
implementation: >-
  Active sweeps apply the necessary workers, including on single-repo and
  multi-repo paths. Inactive sweeps skip. An ordinary terminal launch asks
  first. Stale workflows refuse admission and name the manual command.
  Before normal work, Git publication builds one commit from the worker
  receipts. Recovery restores the original bytes for a failed conversion.
deviations: >-
  The owner's decisions in the Description govern inactive repositories,
  terminal prompts, checkout refusals, symlinks and rejected pushes.
limitations: >-
  Verification uses disposable Linux checkouts and bare remotes. Windows
  and macOS full-suite verification is deferred to release. The reviewer
  also authored the follow-up correction commit.
files:
  docs/contexts/coga-dev/codebase/SKILL.md: "Source map entry for format_bridge.py and the session hooks."
  docs/release-notes/format-migration-bridge.md: "Operator release note for the bridge."
  src/coga/format_bridge.py: "Temporary shared admission check and worker dispatch."
  src/coga/launch.py: "Ordinary outermost launch opts into the bridge before reading status."
  src/coga/migration_files.py: "Capture exact worker inputs and outputs, install the changes, and restore on failure."
  src/coga/recurring.py: "scan_due and unmigrated_templates accept a shared LegacyLedger."
  src/coga/recurring_runner.py: "Sweep and named-launch hooks; --all child suppression marker."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "New Format migration bridge section owning the contract."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Status rewrite now runs through the bridge until 2027-03-09."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Ledger conversion and run retirement through the bridge."
  src/coga/resources/templates/coga/bootstrap/migrate-in-progress/ticket.py: "Declare the status and audit-log paths for bridge publication."
  src/coga/resources/templates/coga/bootstrap/migrate-recurring-state/ticket.py: "Declare carrier, run removal and log retirement changes."
  src/coga/resources/templates/coga/bootstrap/skills/git/migration-publish/SKILL.md: "Packaged Git step description."
  src/coga/resources/templates/coga/bootstrap/skills/git/migration-publish/run.py: "Verify worker inputs, commit their outputs, push, update the local index, and retain rejected commits."
  src/coga/session.py: "Session ownership and session-exit suppression."
  src/coga/validate.py: "Extract stale_workflow_reason for reuse; severity unchanged."
  tests/conftest.py: "Reset session flags between in-process tests."
  tests/required_package_resources.txt: "Require the new packaged script."
  tests/test_format_bridge.py: "Subprocess CLI tests on a bare remote plus detection budget."
  tests/test_packaging.py: "List the new packaged run.py."
  tests/test_recurring.py: "Legacy-ledger sweep now migrates; named launch refuses with the command."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: b73ca92ebd6ca3b635c0dcd8600fb49c9f97b91f
  base: 6b06759c0d315df6f0b13ff428e80396b2a690ca
  detail: >-
    Codex traced the full base-to-head diff and independently reproduced
    failures on Claude's implementation. After owner confirmation Codex
    wrote and reviewed the follow-up corrections. The focused checks cover
    actual CLI entry points, concurrent changes, rejected pushes and recovery.
    All findings were resolved on the reviewed head.
checks:
  - command: TMPDIR="$TMPDIR/reviewed-tests" PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: b73ca92ebd6ca3b635c0dcd8600fb49c9f97b91f
    base: 6b06759c0d315df6f0b13ff428e80396b2a690ca
    detail: "Pop!_OS 24.04 LTS, Python 3.12.12. 3243 passed and 27 skipped in 274.69s."
  - command: PYTHONPATH=$PWD/src "$TMPDIR/py311-review/bin/python" -m pytest -q -p no:cacheprovider tests/test_format_bridge.py tests/test_migrate_recurring_state.py
    status: passed
    head: b73ca92ebd6ca3b635c0dcd8600fb49c9f97b91f
    base: 6b06759c0d315df6f0b13ff428e80396b2a690ca
    detail: "Pop!_OS 24.04 LTS, Python 3.11.15. 47 passed in 25.11s."
  - command: PYTHONPATH=$PWD/src .venv/bin/coga validate --json
    status: passed
    head: b73ca92ebd6ca3b635c0dcd8600fb49c9f97b91f
    base: 6b06759c0d315df6f0b13ff428e80396b2a690ca
    detail: "Pop!_OS 24.04 LTS, Python 3.12.12. Exit 0 with 0 errors and 70 warnings, none on this ticket."
```
