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
step: 4 (review)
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

pr: https://github.com/FastJVM/coga/pull/1388
branch: coga/idle-repo-issue
base: main
remote: origin
reviewed: 5ed52a1951ad5ce2169ba576de18bc48164f7ead

## Implement handoff

- Plan confirmed by the owner in the attended session before any code was written.
- A repo with no non-recurring activity is now inactive (`recurring_activity.check_activity`). A fresh `coga init` already writes a `coga-build` created event, so new repos stay active with no extra code.
- `recurring_runner.run_recurring_scan` refuses (exit 2) while `coga/log.md` exists in the tree being swept, including with `--force`. The message is `validate.LEGACY_SHARED_LOG_MESSAGE`, shared with the validate warning.
- Consequence: the format bridge's in-sweep `migrate-recurring-state` path is now unreachable, because `LegacyLedger` reads only `coga/log.md`. Docs in `coga/recurring`, `coga/git` and the `format_bridge` docstring now say so. The bridge code was left in place, since it is deleted after 2027-01-31 (simplify/9), and named launches still use it.
- Tests: the sweep fixtures that are not about the gate seed one recent event via `conftest.seed_recent_activity` (a retired log). Format-bridge sweep tests use `_legacy(..., ledger=False)`. `test_failure_outside_git_restores_the_first_workers_changes` now admits the bridge directly, because a sweep refuses first.

## Peer review

- Owner approved both corrections before edits. Codex reproduced silent inactivity on permission denial and invalid UTF-8. The sweep now warns and stays active even if other logs are old. Status still tolerates missing timestamps.
- The original checkout check blocked migrated repos with a stale local log. The refusal now runs after worktree handoff. Verified with disposable Git remotes that a checkout-only log has no effect and a base-only log refuses even after local deletion. Outside Git the check runs in place.
- Corrected in abe62b466. Reconciled via ticket-enter rebase and retained published history without a force push. Verified the merge did not alter the corrected tree.
- Both repo-wide validation errors reproduce on base 4a8c24567. The active tickets session-publish-refuses-a-carried-ticket-on-its-ow and session-publish-refuses-mergeable-state-on-a-stale reference coga/git/session-publish, absent on both trees. Left those tickets untouched.

## PR

```yaml
title: Treat repos with no recorded activity as inactive for recurring sweeps
author: claude
author_evidence: >-
  Claude Code (claude-opus-5-5) implemented the change. Codex made the two
  owner-approved corrections in abe62b466 during peer review.
head: 5ed52a1951ad5ce2169ba576de18bc48164f7ead
base: 4a8c2456746d58d9b4aa35887e0ecf8bfabdf8b5
depth: deep
rationale: >-
  Repo-wide validation fails on the same two unrelated context references as the base.
  Review the read-error fallback and the scope of the migration refusal. An unreadable
  activity log permits ordinary jobs even when all readable activity is old.
implementation: >-
  No ordinary activity means inactive since "never". Sweeps refuse a retired coga/log.md
  even with --force and name coga launch bootstrap/migrate -- --apply. Git sweeps check
  the fetched base. Outside Git they check the working directory. Read or decode errors
  produce a warning and keep the repo active.
deviations: >-
  The review fixed silent read failures in logfile.py and moved the refusal after worktree
  handoff with owner confirmation. Updated the format bridge documentation to explain why
  sweeps can no longer migrate the ledger automatically.
limitations: >-
  Named recurring launches retain the temporary format bridge. Native Windows and macOS
  verification is deferred to release. Python 3.11 verification covers the affected tests.
files:
  docs/contexts/coga-dev/internals/recurring-admission/SKILL.md: "Locate the refusal and read-error handling in the sweep."
  src/coga/format_bridge.py: "Explain why sweeps never reach ledger migration."
  src/coga/logfile.py: "Surface activity read and decode failures while preserving status timestamps for readable tickets."
  src/coga/recurring_activity.py: "Mark empty history inactive and report read failures for both callers."
  src/coga/recurring_runner.py: "Refuse the shared log in the tree being swept and explain how to publish the migration."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Correct the format bridge migration list for sweeps."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Distinguish sweeps from named launches during ledger migration."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/inactivity/SKILL.md: "Document empty history, initialization, read failures and migration."
  src/coga/validate.py: "Share the migration message with the runner."
  tests/conftest.py: "Provide a recent ordinary activity fixture."
  tests/test_create.py: "Keep the silent-create sweep active."
  tests/test_format_bridge.py: "Cover a base-only shared log, forced migration checks and rollback."
  tests/test_init.py: "Verify fresh initialization produces ordinary activity."
  tests/test_logfile.py: "Check that an unreadable ticket log affects the sweep and leaves other status timestamps available."
  tests/test_recurring.py: "Exercise refusal, empty and recurring-only histories, recent activity and real reader failures."
  tests/test_recurring_activity.py: "Check inactivity since never."
  tests/test_recurring_worktree.py: "Prove a local-only shared log cannot block the base and seed the nested sweep."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 5ed52a1951ad5ce2169ba576de18bc48164f7ead
  base: 4a8c2456746d58d9b4aa35887e0ecf8bfabdf8b5
  detail: >-
    Codex reviewed the full 17-file diff against the merge base and traced the CLI,
    scan recipe, --all, worktree, format bridge and log readers. No overlap with Claude's
    implementation session. Codex wrote and self-reviewed the two peer-review corrections.
    Reproduced both findings before the fixes and verified both on the corrected tree
    with disposable Git remotes and unreadable files. No unresolved findings in this diff.
checks:
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 5ed52a1951ad5ce2169ba576de18bc48164f7ead
    base: 4a8c2456746d58d9b4aa35887e0ecf8bfabdf8b5
    detail: "Pop!_OS 24.04 LTS Linux, Python 3.12.12, 3192 passed, 27 skipped, 0 failed in 295.15s."
  - command: TERM=dumb PYTHONPATH=$PWD/src "$TMPDIR/py311/bin/python" -m pytest -q -p no:cacheprovider tests/test_recurring_activity.py tests/test_logfile.py tests/test_recurring.py tests/test_recurring_worktree.py tests/test_format_bridge.py tests/test_init.py::test_freshly_initialized_repo_is_active_for_recurring tests/test_views.py
    status: passed
    head: 5ed52a1951ad5ce2169ba576de18bc48164f7ead
    base: 4a8c2456746d58d9b4aa35887e0ecf8bfabdf8b5
    detail: "Pop!_OS 24.04 LTS Linux, Python 3.11.15 in a temporary uv environment, 331 passed, 0 skipped, 0 failed in 50.60s."
  - command: COGA_SESSION_ROOT="$PWD/coga" PYTHONPATH="$PWD/src" .venv/bin/coga validate --task idle-repo-issue --json
    status: passed
    head: 5ed52a1951ad5ce2169ba576de18bc48164f7ead
    base: 4a8c2456746d58d9b4aa35887e0ecf8bfabdf8b5
    detail: "One ticket checked, no issues."
  - command: COGA_SESSION_ROOT="$PWD/coga" PYTHONPATH="$PWD/src" .venv/bin/coga validate --json
    status: failed
    head: 5ed52a1951ad5ce2169ba576de18bc48164f7ead
    base: 4a8c2456746d58d9b4aa35887e0ecf8bfabdf8b5
    detail: "Two broken-context errors on unrelated session-publish tickets reproduced on the base, plus 55 obsolete-key and 2 large-blackboard warnings."
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 5ed52a1951ad5ce2169ba576de18bc48164f7ead
    base: 4a8c2456746d58d9b4aa35887e0ecf8bfabdf8b5
    detail: "No whitespace errors."
```
