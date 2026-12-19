---
title: 12-Run packaged one-time jobs once per repo after an upgrade
status: active
owner: nicktoper
created: 2026-12-09 20:49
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

Give a Coga maintainer a repeatable way to roll out one format change
across known repositories. An agent taking over halfway through should
know which repos still need attention, which changes reached their base
branches, and where it is safe to resume.

Write a local procedure context at `docs/contexts/coga-dev/migration/SKILL.md`.
A maintainer attaches `coga-dev/migration` to the ticket for a specific
migration and starts the rollout explicitly. The ticket supplies the actual
change and scope. The skill explains how to carry it out and verify it.

### Acceptance criteria

- [x] **Find and use the skill.** Index it under “Develop Coga” in
  `docs/README.md`. Show how to attach it with `contexts:` and what the
  rollout ticket must supply. Keep the procedure local to Coga development.
- [x] **Define the change.** Start with a concrete old state, desired state,
  read-only check, applicable conversion and recovery path. Specify when
  it is safe to upgrade the reader relative to changing the data. If the
  new reader rejects old state, explain how to inspect and convert it
  before relying on that reader.
- [x] **Inventory the rollout.** Establish the owner's target list, the
  selected Coga root and authoritative branch for each repo. Distinguish
  multiple clones of one remote from independent repos. Identify any
  checkout-local work separately. Record deferred or inaccessible targets
  and why. Discovery alone grants no permission to edit or publish.
- [x] **Inspect before writing.** Check the current base and local changes,
  then use the migration's own evidence to distinguish already current,
  needs conversion and ambiguous or conflicting state. Leave current
  targets untouched. Preserve unrelated work and stop on uncertainty.
  Honor session grants for other repos and for any branch rewrites.
- [x] **Apply and verify.** Use the smallest suitable edit or existing
  migration command. Review the intended diff, repeat the detection check,
  and validate the result with the target Coga version. Show how to verify
  the complete change on the intended remote base when publication is
  required. Account for the command's own publication behavior.
- [x] **Stop and resume.** On partial writes, failed verification or a
  rejected push, stop and record the actual local and remote state. Keep
  the work recoverable. Recheck both before deciding whether to finish
  publication, repair the change or retry. Never infer completion from
  a previous attempt or blindly repeat a destructive step.
- [x] **Leave a handoff.** Include a compact example table for the rollout
  ticket's blackboard with target, before/after evidence, outcome, published
  revision where applicable, and remaining action. A deferred repo stays
  visible. State what evidence supports retiring temporary migration code
  and surface any uncovered repos for an explicit owner decision.
- [x] **Exercise the instructions.** Walk through a hypothetical migration
  with one current repo, one stale repo whose push is rejected, and one
  deferred repo. Show the next agent how to resume without reapplying a
  local edit or claiming a failed push landed. Record the walkthrough,
  check the topic resolves locally, run `coga validate --json`, and follow
  `coga-dev/testing` for applicable Linux checks and receipts.

### Proposed shape

Use one short checklist and a worked example. Keep the inventory and
results on each rollout ticket. Link to the owning command for the actual
conversion and to `coga/git` for publication behavior. Use the example to
show what evidence changes the next action. A future migration should be
able to use the skill without editing it.

### Out of scope

- Running a migration, modifying another repo, or changing the existing
  format bridge or its retirement schedule.
- Automatic catch-up, a one-time job registry, a per-repo ledger, or any
  change to launch, sweeps, init, validation, packaging or CLI behavior.
- A new workflow, an installed user skill, or a generic conversion script.

## Context

The earlier rollout mixed safe local conversions with a frozen-workflow
rewrite that can affect published branches. See simplify/9 and the
[format bridge](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md#format-migration-bridge).
The [existing migration command](../../../../src/coga/resources/templates/coga/bootstrap/migrate/ticket.md)
illustrates detection, a report before apply and a repeat check.
The skill should work after temporary commands retire.

Read `coga-dev/project-stage` on bounded migrations and `coga/knowledge`
on reusable procedures. Follow `coga/context-layout` for the audience and
`coga-dev/recurring/verify` for an example of a local procedure.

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

## Dev

pr: https://github.com/FastJVM/coga/pull/1374
branch: coga/simplify-12-run-packaged-one-time-jobs-once-per-
base: main
remote: origin
reviewed: 117ee8b117674c6271c962674d59e665d344c3c6

## Owner review (2026-12-18)

The owner chose a maintainer skill for explicit rollouts across known
repos. The current conversions have a bridge and this proposal had no
new job to ship. The tradeoff is that someone must initiate each rollout
and revisit any deferred repos. Reconsider automation when a concrete
migration can wait for a sweep and safely tolerate replay.

## Evaluator review

Disposition of the runner review after the scope change, in original order.

1. Drop the at-most-once promise. Check actual state before every retry.
2. Verify publication of the whole migration. A ticket note records evidence
   and has no role in deciding whether a conversion committed.
3. Stop on partial failure and document how to resume. The skill cannot
   suspend recurring work, so plan the rollout around incompatible state.
4. No automated notices or activity changes.
5. Count only verified outcomes as complete. Explicitly account for any
   remaining repos before retirement.
6. No runner, command modes, exit codes or override rules to define.

The sweep and ledger questions no longer apply. The complete review and
earlier design are retained below.

## Implement handoff (2026-12-18)

Claude added the local migration topic and both entry points in
`83823c9516c26d6c329534230be306de269c50b2` against
`1cb7e03edfd49c6ddba2cfb171f5707d7eedc1a8`. Historical Linux receipt on
Pop!_OS 24.04 LTS, Python 3.12.12 with TERM=dumb from implementation
(`PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -x -p no:cacheprovider`)
was 3184 passed, 27 skipped, 0 failed in 247s. Local resolution passed.
`PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json` exited
1 with 148 ok, 57 warnings and five errors on `idle-repo-issue`.

## Peer review (2026-12-18)

Codex reproduced early publication in a seeded fixture with a disposable
bare remote. Outermost validation published a pending task file and left
a recurring file behind. With the owner's approval, `117ee8b11` moves
session protection ahead of inspection and requires positive evidence
for each affected ref. The documented command kept both files local.
The owner's separate repair ticket covers the five validation errors
on `idle-repo-issue`, identical on an export of `origin/main` at `ec2d64675`.

Walkthrough verified on paper. Alpha has two ranks and stays untouched.
Beta's rejected push leaves three local renames and no published revision.
A new session renews grants and compares the checked paths and values
on both sides. The local commit survives the rebase, so only the fourth
ticket needs editing. All four values must match at the fetched and
advertised tip before recording publication. A missing key or changed
value fails the check. Gamma remains deferred and blocks retirement
pending verification or explicit owner acceptance. No migration was run.

The packaged rebase replayed the implementation commit. Merging the
published branch tip back changed no files and preserved a fast-forward
handoff. Only the three documentation files differ from the base.

An earlier run of the same peer-review suite command on Pop!_OS 24.04
LTS with Python 3.12.12 started at
`83823c9516c26d6c329534230be306de269c50b2` and passed 3184 with 27 skips
and 0 failures in 239.81s. The checkout changed while it ran. Only the
fresh run at the approved commit below counts for review.

## PR

```yaml
title: Document how to roll out and resume Coga format migrations
author: claude
author_evidence: >-
  The implement session ran Claude Opus 5.5. Codex wrote the reviewed
  safety corrections during peer review after owner confirmation.
head: 117ee8b117674c6271c962674d59e665d344c3c6
base: ec2d64675f9c6629d966ad79766b23e53bba5969
depth: deep
rationale: >-
  Inspect the publication safeguards and the rejected push example.
  The Linux suite passed. Repo validation still fails on an unrelated
  frozen workflow, with the same five errors on the base.
implementation: >-
  A maintainer attaches coga-dev/migration to a rollout ticket. The
  checklist covers reader compatibility, scope, grants, conversion,
  verification and recovery. The handoff distinguishes current,
  unpublished and deferred targets.
deviations: >-
  The project-stage topic also links to the procedure. No runtime,
  packaging or bridge behavior changed.
limitations: >-
  The three-repo walkthrough is hypothetical. The publication probe used
  a disposable local remote. Python 3.11 was outside the checkout test
  environment. Native Windows and macOS checks are deferred to release.
files:
  docs/contexts/coga-dev/migration/SKILL.md: "Local checklist and worked handoff."
  docs/README.md: "Index the topic under Develop Coga."
  docs/contexts/coga-dev/project-stage/SKILL.md: "Link from bounded migrations."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 117ee8b117674c6271c962674d59e665d344c3c6
  base: ec2d64675f9c6629d966ad79766b23e53bba5969
  detail: >-
    Codex had no overlap with Claude's implementation session. I read
    both full diffs, traced the CLI session exit and migration commands,
    reproduced early publication and walked the rejection and retry.
    I wrote and rechecked the corrections myself. They isolate validation,
    verify replacement values and affected refs, and require fresh grants
    on resume. No unresolved findings on this change.
checks:
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 117ee8b117674c6271c962674d59e665d344c3c6
    base: ec2d64675f9c6629d966ad79766b23e53bba5969
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.12.12. 3184 passed, 27 skipped, 0 failed in 238.15s.
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json
    status: failed
    head: 117ee8b117674c6271c962674d59e665d344c3c6
    base: ec2d64675f9c6629d966ad79766b23e53bba5969
    detail: >-
      Exit 1. 148 ok, 57 warnings, 5 errors. All issues also appear in
      the base export. Four legacy skills keys and one missing step
      instruction on idle-repo-issue account for all errors.
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --task "$COGA_TASK_SLUG" --json
    status: passed
    head: 117ee8b117674c6271c962674d59e665d344c3c6
    base: ec2d64675f9c6629d966ad79766b23e53bba5969
    detail: "One ticket validated with zero issues."
  - command: >-
      PYTHONPATH=$PWD/src .venv/bin/python -c 'from pathlib import Path; from coga.config import load_config; from coga.paths import resolve_context_path; assert resolve_context_path(load_config(), "coga-dev/migration") == Path("docs/contexts/coga-dev/migration/SKILL.md").resolve()'
    status: passed
    head: 117ee8b117674c6271c962674d59e665d344c3c6
    base: ec2d64675f9c6629d966ad79766b23e53bba5969
    detail: >-
      Local context resolution passed. Also verified the example contexts
      list and the destinations of both incoming and four outgoing links.
  - command: >-
      COGA_SESSION_ROOT="$PWD" PYTHONPATH="$candidate/src"
      "$candidate/.venv/bin/python" -m coga.cli validate --json
    status: passed
    head: 117ee8b117674c6271c962674d59e665d344c3c6
    base: ec2d64675f9c6629d966ad79766b23e53bba5969
    detail: >-
      Ran from the seeded fixture's Coga root with candidate set to the
      checkout. Both pending files stayed local and git ls-remote showed
      an unchanged base on the disposable bare remote.
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 117ee8b117674c6271c962674d59e665d344c3c6
    base: ec2d64675f9c6629d966ad79766b23e53bba5969
    detail: "No whitespace errors in the three-file documentation diff."
```

## Superseded designs

### 2026-12-18 — Packaged one-time jobs on recurring sweeps

Superseded by: A local maintainer skill for explicit migrations.
Reason: The known rollout needs a repeatable procedure. A permanent runner
would ship without a job and could replay changes before publication.

#### Description

One-shot migrations reach a repo only when someone remembers to launch them.
simplify/9 had to run three of them by hand in eleven repos before it could
delete them. The owner asked (2026-12-07) for a "one-time recurring task": a
packaged job that runs once in each repo after an upgrade, records that it
ran, and never runs again there. A future migration then ships as such a job
and reaches every repo that sweeps, with no manual launch.

Done means: Coga can ship a one-time job in the package. Each repo runs it
at most once, without being asked, and keeps a committed record that it ran.
A repo that skips several releases runs every job it missed, in order.
Validation reports a job that failed or is still pending.

##### Owner decisions (2026-12-18, design step)

- **Trigger: the recurring sweep, plus validation.** A sweep runs pending
  one-time jobs in its temporary worktree before it schedules recurring
  jobs. Its final push publishes them. `coga validate` warns about pending
  jobs and names the manual command. `coga launch` and named
  `coga recurring launch` are unchanged. Accepted cost: a repo that never
  sweeps runs nothing until someone runs the command, and upgraded code can
  meet un-migrated state until then.
- **Safety: `attended: true`.** Jobs run unattended by default. A job
  marked `attended: true` is never run by a sweep. It stays pending, and
  every job after it waits so the order holds. Only the manual command
  runs it.
- **Failure: record and stop.** A failed job is recorded as failed in the
  ledger. The sweep alerts, and later one-time jobs wait. Nothing retries
  it automatically: a human reruns the manual command, which retries it.
- **Inactive repos are skipped.** A sweep that the inactivity gate stops
  (not `--force`) runs no one-time job, which matches simplify/13.

##### Acceptance criteria

- [ ] **Package home.** A one-time job is a directory
  `src/coga/resources/templates/coga/bootstrap/once/jobs/<id>/` holding
  `README.md` and `run.py`. `<id>` is `YYYY-MM-DD-<slug>`: the date the job
  was authored, then a lowercase hyphenated slug. Jobs run in ascending
  `<id>` order. `README.md` has YAML frontmatter with a required `title:`
  and an optional `attended: true`; any other key, or a non-boolean
  `attended`, is a job definition error. The body says what the job changes
  and why.
- [ ] **Job contract.** `run.py` runs as `python run.py --apply` with
  the selected Coga root as cwd and the current interpreter. Exit 0 means
  done. It writes only under the Coga root and never runs Git. Recording,
  committing and publishing belong to the runner and its caller.
- [ ] **Ledger.** A committed `coga/recurring/once.toml` with one `[jobs]`
  table maps each `<id>` to one string value:
  `"ran YYYY-MM-DD"`, `"failed YYYY-MM-DD: <reason>"` or
  `"skipped YYYY-MM-DD: fresh repo"`. A missing file means no job has run.
  Invalid TOML, an unknown table or key shape, or a value that does not
  match the grammar is a configuration error. Callers report it and never
  guess. An id that the package no longer ships is ignored. A job is
  **pending** when the package ships it and the ledger has no entry for it,
  or the entry is `failed`.
- [ ] **Runner `bootstrap/once`.** `coga launch bootstrap/once` reports
  the pending jobs in order, with titles and any `attended`/`failed` state,
  and changes nothing. `coga launch bootstrap/once -- --apply` runs every
  pending job in order, including attended and failed ones. After each job
  it rewrites the ledger, then stops at the first failure. With `--sweep`
  added it is the unattended variant: it stops *before* an attended job or
  a job recorded as failed, and leaves that job and every later one
  pending. Exit codes: 0 when nothing is left pending, 1 when a job failed
  in this run, 3 when the unattended variant stopped at an attended or
  previously failed job, 2 for usage or configuration errors. `failed`
  records the job's exit code and its last non-empty stderr line,
  truncated to one line. The runner makes no commit; after a manual
  `--apply` the human commits the ledger and the job's changes.
- [ ] **Sweep.** In `run_recurring_scan()`, after the format bridge admits
  the sweep and the inactivity decision is known, a repo with any pending
  job runs the runner as a subprocess with `--apply --sweep`, unless the
  sweep is inactive and not forced. A current repo with nothing pending
  starts no subprocess. Exit 0 continues to scheduling. Exit 1 sends one
  `recurring-error` alert naming the job and reason, logs it, and ends the
  sweep with exit 2 *before* any recurring job is scheduled. The ledger
  entry is still published by the worktree push. Exit 3 prints and logs
  one notice naming the waiting job and
  `coga launch bootstrap/once -- --apply`, then continues to scheduling.
  It is not an error and does not set exit 2 (see Open Questions). Exit 2
  is a template-error-style failure: alert and exit 2 before scheduling.
- [ ] **Fresh repos.** `coga init`, when it writes the fresh scaffold,
  also writes `coga/recurring/once.toml`, marking every job the package
  ships as `skipped <today>: fresh repo`. A fresh repo never runs past
  migrations. Init on an existing repo or clone does not touch the ledger.
- [ ] **Validation.** `coga validate` reports each pending job: kind
  `pending-one-time-job` (warn) for a job without an entry, and
  `failed-one-time-job` (warn) for a job recorded as failed, with the
  reason. Both name `coga launch bootstrap/once -- --apply`. An unreadable
  ledger or a job definition error is one issue (`bad-one-time-job`,
  error) rather than a traceback.
- [ ] **Tests** use a temporary jobs directory, not real packaged jobs.
  Cover the runner: a first run records `ran` and runs the job once; a
  second `--apply` runs nothing because the job is recorded; catch-up runs
  three missed jobs in id order after two are recorded; a failure records
  `failed` and stops, leaving later jobs pending, and a manual `--apply`
  retries it; `--sweep` stops before an attended job and before a failed
  one; and a malformed ledger, `README.md` frontmatter or id is rejected.
  Cover the sweep with a stubbed runner: exit 0 continues, exit 1 alerts
  and schedules nothing, exit 3 continues with a notice, an inactive
  unforced sweep and a repo with nothing pending start no subprocess. Cover
  validation for pending, failed and malformed states, and init seeding.
- [ ] **Docs.** A new user topic `coga/recurring/once` owns the contract:
  layout, job contract, ledger grammar, runner, sweep behavior, safety,
  failure and the retirement rule. `coga/recurring/scheduling` ("What a
  sweep does per template" and "Failures and exit code") and `coga/init`
  link to it. `bootstrap/once/ticket.md` describes the command and points
  to the topic. Add a release note under `docs/release-notes/`. Update
  `coga-dev/codebase` for the new core module and edge runner.
- [ ] **Packaging.** Add the topic to `REQUIRED_BOOTSTRAP_CONTEXT_REFS` and
  the runner's `ticket.md`/`ticket.py` to
  `tests/required_package_resources.txt`. The existing `bootstrap/`
  force-include in `pyproject.toml` ships `bootstrap/once/jobs/`, so
  check a built wheel or the packaging test for an empty `jobs/` directory.
  This ticket ships no real job. If the wheel needs a placeholder to keep
  the directory, add a `jobs/README.md` explaining the layout instead.
- [ ] `python -m pytest` and `coga validate --json` pass; record the Linux
  receipts per `coga-dev/testing`.

##### Proposed shape

1. **Core `src/coga/once.py`** (shared infra: init, validate, the sweep and
   the edge runner all use it). `jobs_dir()` returns
   `packaged_template_path("bootstrap", "once", "jobs")`; tests
   monkeypatch it. `OnceJob` (id, title, attended, path), `load_jobs()`
   (sorted, validated ids and frontmatter), `LEDGER = "once.toml"`,
   `ledger_path(cfg)` (beside `recurring.jobs_file_path(cfg)`),
   `read_ledger(cfg) -> dict[str, Entry]`, `write_ledger(cfg, entries)`
   (atomic, keys in id order, using `atomicio`), `pending(cfg) ->
   list[tuple[OnceJob, Entry | None]]`, and `OnceError` for definition and
   ledger errors. Core reads `README.md` frontmatter only and never imports
   or path-loads `run.py`.
2. **Edge runner `bootstrap/once/ticket.py`** beside its
   `ticket.md`, imports `coga.once` and subprocesses each job's
   `run.py --apply`, piping stderr so it can relay it and capture the last
   line for `failed`. It implements report, `--apply` and `--apply --sweep`
   as specified, and writes the ledger after each job.
3. **Sweep hook** in `src/coga/recurring_runner.py`,
   `run_recurring_scan()`: a small `_run_one_time_jobs(cfg, pub)` called
   between `admit_format(...)` and `scan_due(...)`. It calls
   `once.pending(cfg)` and returns early when the list is empty or the sweep
   is inactive and not forced. Otherwise it runs
   `bootstrap_path(cfg, "once") / "ticket.py"` with `--apply --sweep` and
   maps the exit code as specified, reusing `notify(...,
   kind="recurring-error")` and the session-log outcome logging
   (`_log_outcome` shape, ref `bootstrap/once`). An `OnceError` from
   `pending()` is treated like runner exit 2.
4. **Init**: in `src/coga/commands/update.py`, `copy_fresh_templates()`,
   next to `_write_fresh_job_selection()`, add `_write_fresh_once_ledger()`
   using `once.load_jobs()` and `once.write_ledger()`.
5. **Validation**: a `_check_one_time_jobs(cfg)` in `src/coga/validate.py`,
   called from `run()` beside `_check_legacy_shared_log()`.
6. Tests in `tests/test_once.py` (core and runner) and focused additions to
   the recurring-runner, validate and init tests. Then docs and packaging.

##### Out of scope

- Converting the existing `bootstrap/migrate*` commands or the simplify/13
  bridge (`src/coga/format_bridge.py`) into one-time jobs. simplify/9
  deletes those after 2027-01-31.
- Shipping any real one-time job.
- Running one-time jobs from `coga launch`, named
  `coga recurring launch`, or a session-exit hook.
- Repo-local one-time jobs. Jobs ship only in the package; a local
  `coga/bootstrap/once/` override replaces the runner like any bootstrap
  ticket and is not a supported way to add jobs.
- Detecting that a repo missed a job the package has already retired.
- Agent-backed or multi-step one-time jobs; a job is one deterministic
  `run.py`.

#### Context

##### Retirement rule (for the topic)

Delete a job from the package once every known repo's ledger records it.
That is the same judgment simplify/9 made by hand. Ledger entries for ids
the package no longer ships are ignored. A repo that missed a retired job
must upgrade through the last release that shipped it; the release note
that retires the job says which release that is.

##### Codebase facts

- `src/coga/format_bridge.py`, `admit()`, is simplify/13's temporary
  bridge, called by `recurring_runner.run_recurring_scan()` (through
  `admit_format()`) and by `launch.py`. It shows the subprocess pattern
  (`_run_worker()` runs a packaged `ticket.py --apply` with
  `cwd=cfg.repo_root`) and is deleted by simplify/9. Do not build on its
  journal or Git publisher: the sweep's worktree push already publishes
  everything the sweep changes (`coga/recurring` "Publication").
- `recurring_runner.run_recurring_scan()` computes `activity` with
  `check_activity()` (skipped under `--force`). It then admits the format
  bridge and calls `scan_due()`. `_report_scan()` shows the alert pattern:
  `notify(cfg, ..., kind="recurring-error", important=True, fatal=False)`.
  `_log_outcome()` writes outcome lines to the session log.
- Recurring carriers are not a usable record. In `src/coga/recurring.py`,
  `template_source_for_selection()` reports a state directory without a
  definition as `recurring/<name> holds state but no definition`, so
  per-job carriers would turn into errors once a job is retired. That is
  why the ledger is one file.
- `recurring.jobs_file_path()` resolves `coga/recurring/jobs.toml`, and
  `read_job_selection()` shows the TOML parsing and error style to follow.
  The ledger sits beside it.
- `src/coga/paths.py`: `packaged_template_path()` and `bootstrap_path()`
  resolve packaged resources. Core may return or subprocess a
  `resources/templates` `.py` path but never import it (AGENTS.md
  microkernel rule; `coga-dev/microkernel`).
- `src/coga/commands/update.py`, `copy_fresh_templates()` calls
  `_write_fresh_job_selection()` only for a fresh scaffold. Seed the ledger
  in the same place.
- `src/coga/validate.py`, `run()` adds repo-level issues such as
  `_check_legacy_shared_log()` before walking tasks.
- `bootstrap/migrate/ticket.md` is the model for a bootstrap command
  ticket with report and `--apply` modes. `coga/script-tickets` owns
  invocation, streams and help.
- `pyproject.toml` force-includes the whole
  `src/coga/resources/templates/coga/bootstrap` tree into the wheel.
  `tests/test_packaging.py` holds `REQUIRED_BOOTSTRAP_CONTEXT_REFS`, and
  `tests/required_package_resources.txt` lists required package files.

##### Related

simplify/13 (done) is the time-boxed bridge for the existing migrations
until 2027-01-31; simplify/9 deletes it. This ticket is the general
mechanism a future migration ships through.

##### Provenance

This came out of simplify/9 (deleting the one-shot migrations). That ticket
deliberately left this question out of scope.

#### Open Questions

- **Attended job waiting in a sweep.** The spec makes runner exit 3 (an
  `attended: true` or previously failed job waiting) a notice. The sweep
  then continues to scheduled jobs with exit 0, and `coga validate` carries
  the nag. The alternative is to alert and exit 2 on every sweep until the
  owner runs it. That is louder, but it alerts every hour or day. Confirm
  the notice.
- **Failed job and scheduled work.** The spec ends the sweep before
  scheduling when a one-time job fails *in this run* (exit 1): the
  principles say to stop at the first unclean state. The next sweep sees a
  recorded failure, gets exit 3, and so schedules normally with a notice.
  The repo is blocked for one sweep, not indefinitely. Confirm that
  asymmetry, or choose: always skip scheduling while a failure is recorded,
  or never skip it.
- **Retirement rule.** The spec deletes a job only when every known repo
  has recorded it. A repo that missed it upgrades through the last release
  that shipped it. Confirm, or ask for a package list of retired ids so
  validation can detect the miss.

#### Decisions (design step, 2026-12-18)

The owner chose all four recommendations, answered in session: sweep plus
validate as the trigger, an `attended: true` flag, record-and-stop on
failure, and skip inactive repos. They are recorded under
`### Owner decisions` in the Description.

#### Evaluator review

**Needs revision before implementation.** The body sections compose correctly,
the frozen workflow matches `bootstrap/workflows/code/design-then-implement.md`,
and the shared parser and edge runner fit one PR. The main gap is what
“once” guarantees when execution and publication happen separately.

##### Must fix

1. **Define when a job can run again.** In `src/coga/recurring_checkout.py`,
   `run_in_worktree` starts from the fetched base. A rejected push leaves
   neither success nor failure there. Two sweeps can also read the same
   base. An atomic ledger write cannot prevent either replay. See
   `tests/test_format_bridge.py::test_a_rejected_sweep_push_leaves_the_checkout_and_a_retry_lands_once`.
   Recommend promising no automatic rerun *after the entry reaches the
   base*, requiring idempotent jobs and documenting recovery before the
   next sweep. Strict at-most-once execution would need coordination
   before launch. Test a rejected push followed by another sweep.
2. **Keep changes and ledger together.** Ordinary manual launch runs the
   session exit even on failure (`src/coga/cli.py::_run_with_session`).
   In a scratch repo, `bootstrap/workflows/_scripts/git/session-exit/session_publish.py::state_candidates`
   selected the edited ticket alone. The next sweep can see migrated
   tickets without their ledger. Specify how manual apply keeps both for
   the human to commit and push from an up-to-date base. Separately,
   `recurring_checkout._commit` force-adds only logs. With `once.toml`
   ignored, it committed the ticket alone too. Require the new ledger
   to be tracked or refuse before running. Test both publication paths.
3. **Decide what failure publishes.** `run_in_worktree` calls `_publish`
   even on exit 2. A job that edits a ticket then exits 1 publishes the
   partial edit alongside `failed`. The next sweep schedules against it.
   Require jobs to leave usable, retryable state on failure or specify
   rollback. Test a write then failure against the remote, including the
   next sweep. This affects the scheduling choice under Open Questions.
4. **Keep sweep notices out of inactivity.** In a 14-day probe using
   `src/coga/recurring_activity.py::check_activity`, a day-13
   `[bootstrap/once]` notice kept the repo active on day 14. Repeated
   exit-3 notices can do that forever. Use a sweep ref under `recurring/`
   or exclude the automated events explicitly. Test the boundary in
   `tests/test_recurring_activity.py`.
5. **Retire only completed jobs.** Under Ledger, `failed` is both recorded
   and pending. The Context retirement rule would permit deleting its
   retry and silently releasing later jobs. Require `ran` or fresh-repo
   `skipped` in every known repo. Preserve retired entries on rewrites.
6. **Finish the runner contract.** Runner assigns no exit to a successful
   report with pending jobs. Suggest 0. Reject read-only apply as in
   `tests/test_migrate.py::test_read_only_launch_can_report_and_refuses_apply`.
   Specify whether a local runner wins during sweeps. `src/coga/paths.py::bootstrap_path`
   always selects the package, while `src/coga/tasks.py::resolve_bootstrap`
   honors the override. Test the chosen behavior and ensure the sweep
   passes the selected `COGA_COGA_OS_ROOT` explicitly since
   `recurring_checkout.detach_from_invoker` clears it.

##### Optional recommendations

- Define how the sweep gets the failing or waiting id after earlier jobs
  succeed. Test a second-job failure with empty stderr, an exit-2
  configuration error, and a forced sweep after bridge admission.
- Include `jobs/README.md` in the required resources. The wheel fixture
  `tests/test_packaging.py::_pristine_source` copies files only. Let the
  ledger writer accept a root path for `copy_fresh_templates`, which
  runs before init writes local config.

Verified against the current code with temporary activity and Git probes
and 12 passing focused tests covering inactivity, rejected pushes, bridge
admission, read-only migration and session exit. No implementation changes.
