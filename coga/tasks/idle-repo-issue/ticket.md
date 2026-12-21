---
title: Recurring inactivity gate treats repos with no readable activity as active
status: active
owner: nicktoper
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: implement
    assignee: agent
    requires: branch
    contexts:
    - coga/steps/code/implement
  - name: peer-review
    assignee: other-agent
    contexts:
    - coga/steps/code/peer-review
  - name: push-and-open-pr
    run: git/push-and-open-pr
    assignee: agent
    requires: pr
  - name: review
    assignee: owner
    contexts:
    - coga/steps/code/address-pr-comments
step: 2 (peer-review)
agent: claude
---

## Description

The recurring inactivity gate exists so `coga recurring` stops running jobs on
abandoned repos (repos are worked on, abandoned, then picked up again). It
reads activity only from Coga's per-session and per-ticket logs. When it finds
**no** activity it treats the repo as active, so dead repos keep getting
recurring runs:

- **Unmigrated repos.** thinkpick still keeps all its events in the retired
  shared `coga/log.md` (newest 2026-11-11) and has no `coga/log/*.log` or
  `events.log` files. The gate finds 0 log files, reads "no activity" as
  active, and runs recurring jobs on a repo idle for over a month.
- **Migrated repos with only legacy history.** `bootstrap/migrate -- --apply`
  keeps only `created:` dates and recurring serviced periods from `log.md`,
  then deletes it. A repo whose activity lived only there still reads as "no
  activity" after migrating.

Fail loud instead of assuming activity. `coga recurring` must refuse while
`coga/log.md` exists, with an error that names the cause and the fix
(`coga launch bootstrap/migrate -- --apply`). The refusal applies to
`--force` too: the fix is one command, and sweeping over an unmigrated log is
what caused this. A repo with no recorded non-recurring activity counts as
**inactive**: working on it again (opening or launching any ordinary ticket)
writes an event and makes it active.

Done when, with tests: a repo that still has `coga/log.md` gets a
`coga recurring` refusal naming the migration, with and without `--force`; a
repo with no non-recurring activity is reported inactive and skips ordinary
recurring templates; a freshly `coga init`-ed repo is still active; a migrated
repo with recent ticket activity still runs them; and the inactivity context
describes the behavior.

## Context

### Current behavior

- `recurring_activity.check_activity` is the gate. It takes the newest date in
  `logfile.last_activity_map(cfg)`, skips refs starting with `recurring/` or
  `autofix/`, and marks the repo inactive when
  `(today - last).days >= cfg.recurring_idle_days`. When nothing is found
  (`last is None`) it returns active; this is the bug (it becomes inactive). `idle_days = 0`
  disables the gate; a read error is reported and treated as active (keep both).
- `logfile.log_files` lists only `coga/log/*.log`, `coga/log/retired/**/*.log`
  and each ticket's `events.log`. It never reads `coga/log.md`. The line parser
  (`_LINE_RE`) accepts both the old and the `v1` line format, so migrated logs
  parse correctly. This repo checks as active from 183 logs.
- `recurring_runner` (the `coga recurring` scan) calls the gate after
  `format_bridge.admit_format`, which already refuses sweeps for some
  unmigrated recurring state. Look there first for where a `coga/log.md`
  refusal belongs.
- `validate._check_legacy_shared_log` already warns about `coga/log.md` and
  names `coga launch bootstrap/migrate -- --apply`. Reuse that message.
- `--force` and templates with `run_when_inactive: true` still bypass the
  inactivity gate (`RepoActivity.inactive_since` already reports "never" when
  nothing is found). They do not bypass the new `coga/log.md` refusal.

### Docs to update in the same PR

- `src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/inactivity/SKILL.md`
  owns this rule. Edit it, don't attach it.
- `coga/recurring` and `coga/git` inactive-sweep sentences only if their
  wording changes.

### Out of scope

Migrating thinkpick (or any repo) itself, changing `idle_days` semantics, and
counting Git commits as activity (considered and rejected: Coga's own
ticket-state and session-state commits make the Git log unreliable, and
Coga's log is good enough).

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
    status: draft                          # CLI state: draft, active, in_progress, paused, blocked, done, canceled.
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

## Dev

branch: coga/idle-repo-issue
base: main
remote: origin

## Implement handoff

- Plan confirmed by the owner in the attended session before any code was written.
- A repo with no non-recurring activity is now inactive (`recurring_activity.check_activity`). A fresh `coga init` already writes a `coga-build` created event, so new repos stay active with no extra code.
- `recurring_runner.run_recurring_scan` refuses (exit 2) while `coga/log.md` exists. The check runs after the owner and agent checks, before the worktree is created and whatever `--force` says. The message is `validate.LEGACY_SHARED_LOG_MESSAGE`, shared with the validate warning.
- Consequence: the format bridge's in-sweep `migrate-recurring-state` path is now unreachable, because `LegacyLedger` reads only `coga/log.md`. Docs in `coga/recurring`, `coga/git` and the `format_bridge` docstring now say so. The bridge code was left in place, since it is deleted after 2027-01-31 (simplify/9), and named launches still use it.
- Tests: the sweep fixtures that are not about the gate seed one recent event via `conftest.seed_recent_activity` (a retired log). Format-bridge sweep tests use `_legacy(..., ledger=False)`. `test_failure_outside_git_restores_the_first_workers_changes` now admits the bridge directly, because a sweep refuses first.
- Native Windows/macOS verification is deferred to release, per coga-dev/testing. Interpreter: Python 3.12.12; the 3.11 floor was not exercised.

## PR

```yaml
title: Treat repos with no recorded activity as inactive for recurring sweeps
author: claude
author_evidence: >-
  Implement step run by Claude Code (claude-opus-5-5) in an attended session; see Implement handoff.
head: 7695f676d9bef3fa0bf8906d5375207948535ed8
base: 96a2e4b8040e9ea06ddb99dc6247f2132097145f
depth: skim
rationale: >-
  Small behavior change in one gate plus a fail-loud refusal. Read the description for the
  tradeoff: sweeps no longer auto-migrate coga/log.md ledgers, so the operator runs bootstrap/migrate.
implementation: >-
  check_activity marks a repo with no non-recurring activity inactive since "never".
  run_recurring_scan refuses with exit 2, --force included, while coga/log.md exists, and
  names coga launch bootstrap/migrate -- --apply through a message shared with coga validate.
deviations: >-
  Beyond the ticket's doc list, coga/recurring "Upgrading from the log ledger", the coga/git
  format bridge bullet, the format_bridge docstring and coga-dev/internals/recurring-admission
  changed, because they claimed a sweep runs migrate-recurring-state.
limitations: >-
  Named recurring launches (coga recurring launch / coga launch recurring/x) do not refuse on
  coga/log.md; the ticket scoped the refusal to the sweep. The now-unreachable sweep ledger branch
  of the format bridge is left for simplify/9 to delete. Python 3.11 floor not exercised locally.
files:
  docs/contexts/coga-dev/internals/recurring-admission/SKILL.md: "Record where the coga/log.md sweep refusal sits and why."
  src/coga/format_bridge.py: "Docstring: a sweep never reaches the ledger case."
  src/coga/recurring_activity.py: "No recorded non-recurring activity is inactive."
  src/coga/recurring_runner.py: "Refuse every sweep, --force included, while coga/log.md exists."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Format bridge: sweeps no longer run migrate-recurring-state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Upgrading from the log ledger: sweep refuses; bridge covers named launches."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/inactivity/SKILL.md: "Owner topic: no-activity rule, init, read errors, coga/log.md refusal."
  src/coga/validate.py: "Share LEGACY_SHARED_LOG_MESSAGE with the runner."
  tests/conftest.py: "seed_recent_activity helper for sweep fixtures not about the gate."
  tests/test_create.py: "Seed activity in the silent-create sweep test."
  tests/test_format_bridge.py: "Sweep refusal with and without --force; other sweep tests avoid coga/log.md."
  tests/test_init.py: "A freshly initialized repo is active."
  tests/test_recurring.py: "Refusal with/without --force; no activity and recurring-only skip; recent ticket activity runs."
  tests/test_recurring_activity.py: "No recorded activity is inactive since never."
  tests/test_recurring_worktree.py: "Seed activity in the nested --all second repo."
review:
  reviewer: none
  kind: none
  status: not-run
  detail: "Implement step; the workflow review step performs review."
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 7695f676d9bef3fa0bf8906d5375207948535ed8
    base: 96a2e4b8040e9ea06ddb99dc6247f2132097145f
    detail: "3189 passed, 27 skipped (Linux, Python 3.12.12), after rebasing onto origin/main."
  - command: .venv/bin/coga validate --json
    status: passed
    head: 7695f676d9bef3fa0bf8906d5375207948535ed8
    base: 96a2e4b8040e9ea06ddb99dc6247f2132097145f
    detail: "No errors; only pre-existing warnings (55 obsolete-key, 2 large-blackboard)."
```
