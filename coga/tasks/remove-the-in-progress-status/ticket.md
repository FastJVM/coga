---
title: Remove the in_progress status
status: done
owner: nicktoper
created: 2026-11-25 22:31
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
agent: claude
---

## Description

Owner decision (2026-11-25, while revising run-a-workflow-step-script-that-publishes-only-the): remove the `in_progress` status. Today `coga launch` writes `active -> in_progress` when a step starts, but with step scripts the ticket is published to the base only at step changes (`exit`), so the base would show a stale `active` for the whole session. Removing the status removes that write. `done` stays. Scope: lifecycle table and writers, launch, bump's `in_progress` requirement, status/show, megalaunch, validate, notifications, docs (`coga/lifecycle`, `coga/launch`), and a migration for live `in_progress` tickets.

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
      steps:
        - name: open-branch
          run: git/open-branch               # Local-first skill directory containing run.py.
          assignee: agent
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (open-branch)                    # One-based position plus name; CLI removes this on completion.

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

pr: https://github.com/FastJVM/coga/pull/1307
reviewed: 35165951698ca89c7f64b543b39ac6443e7bfe31
branch: coga/remove-the-in-progress-status
base: main
remote: origin

## Decisions (implement, 2026-11-29)

- `active` now covers waiting and running work; no command writes a start
  status. Status no longer says whether a session is live.
- Launch `▶️ started` post and `started (active → in_progress)` log line
  removed: without a status flip there is no once-per-task dedupe, and the
  existing `launched …` log line remains the audit record.
- Forward `coga bump` requires `active` (the owner-step special case is
  gone). Rewind: `active` may target a human step (an active owner step is
  completable by the owner's bump); `paused` still must target an agent step.
- `coga owner`: the `in_progress` gates and `--assist-stopped` were proxies
  for "a session may be live"; removed with the status. The own-supervised-
  session refusal stays.
- `stuck-in-progress` validate heuristic and `--idle-hours` (validate,
  validate-drift, Dream skill) removed: idle `active` work is normal queue state.
- Promote-recurring refuses `blocked` or `active` past its first step.
- Migration is edge code (`coga_edge/migrate_in_progress.py`); the kernel's
  invalid-status message points at `coga/lifecycle` because kernel code may
  not name `coga_edge` (test_edge_distribution).

## Handoff

- After merge, preview `python -m coga_edge.migrate_in_progress` on the
  base checkout, then run it with `--apply` and commit the ticket and audit
  log changes. The rehearsal found 25 legacy tickets in the committed base
  snapshot and validated successfully after migration.
- `validate-drift-stuck-in-progress-in-progress-ticke` tracks a drift class
  this change deletes; the owner can cancel it once this merges.
- A supervisor started from pre-change Coga can still write the old status.
  If it leaves this ticket at `in_progress` again, let that run exit and use
  the migration's `--path` option before advancing with the feature CLI.
- Native Windows/macOS verification deferred to release (coga-dev/testing).

## Peer review (2026-11-30)

- Rebased onto `fcfa377e8338f8321b85a460b8360a38c706bc05` and resolved
  six conflicts. Preserved the base's recurring step hooks and restored
  the live ticket and all five unpublished audit lines.
- Restored launch validation without a start write. Invalid statuses refuse
  launch, forced recurring activation, and promotion. The migration now
  writes atomically and preserves line endings and all other ticket bytes.
- The first full run exposed two test cases added on main that still mocked
  the removed start writer. The corrected cases assert that delegated launch
  leaves the period unchanged before completion, including when its exit hook
  later fails. The final full suite passed.

## PR

```yaml
title: Remove the in_progress status
author: claude
author_evidence: >-
  Claude (claude-opus-5-5) implemented the change in the earlier megalaunch
  session. Codex authored follow-up corrections during peer review.
head: 35165951698ca89c7f64b543b39ac6443e7bfe31
base: fcfa377e8338f8321b85a460b8360a38c706bc05
depth: deep
rationale: >-
  The change affects the stored lifecycle, launch and recurring dispatch,
  workflow advancement, and public CLI options. Existing tickets need
  migration after upgrading.
implementation: >-
  Queued and running work both use active. Starting an agent or script
  validates the ticket and records the launch. Forward bump requires active.
  The migration rewrites the old status to active and preserves the step and
  every other byte.
deviations: >-
  Drops coga owner --assist-stopped and the stalled-status heuristic with
  --idle-hours. Promotion refuses blocked tickets and active tickets past
  step one. Recurring sweeps prioritize resumable pauses and otherwise admit
  active periods without inferring whether they ran before.
limitations: >-
  The base snapshot contains 25 legacy tickets awaiting the post-merge
  migration. A process started from pre-change Coga can still write the old
  status until that process exits.
files:
  coga/recurring/usage-report/ticket.py: "Docs/comments describe `active` instead of the removed `in_progress`."
  coga/skills/coga/usage-report/post/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  coga/workflows/usage-report/post.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  docs/contexts/coga-dev/codebase/SKILL.md: "Point to the lifecycle migration and its owning topic."
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: "Remove the deleted start writer from the validation inventory."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  docs/contexts/coga-dev/internals/notifications/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/bump.py: "REWINDABLE_STATUSES is `active` and `paused`."
  src/coga/commands/block.py: "`coga block` accepts `active` or `blocked`."
  src/coga/commands/bump.py: "Forward bump requires `active`; remove the owner-step special case; only a paused rewind must target an agent step."
  src/coga/commands/init.py: "Generated agent guide no longer mentions in-progress work."
  src/coga/commands/mark.py: "`mark paused`/`mark done` accept `active` only."
  src/coga/commands/owner.py: "Remove the `in_progress` gates and the `--assist-stopped` flag; keep the own-supervised-session refusal."
  src/coga/commands/unblock.py: "Resolve asks on `active`; drop the in-session `in_progress` flip."
  src/coga/commands/validate.py: "Remove the `--idle-hours` option."
  src/coga/compose.py: "Update comments that referred to the `in_progress` write."
  src/coga/launch.py: "Preserve launch validation, refuse legacy status, and chain on active without a start write or post."
  src/coga/launch_script.py: "Validate before executing the script and chain on active without a start write."
  src/coga/lifecycle.py: "Drop `in_progress` from VALID_STATUSES and the status display order."
  src/coga/logfile.py: "Delete `last_activity`, whose only caller was the removed heuristic."
  src/coga/mark.py: "Delete `mark_in_progress`."
  src/coga/recurring.py: "A live recurring task is `active`; dead-sweep orphans are no longer special-cased as resuming."
  src/coga/recurring_runner.py: "Validate delegate admission and forced activation. Audit the delegate launch and finalize from active."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "Describe launch validation and running a step without a status write."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Owner topic for the status table, bump/rewind rules and the migration."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/period-task/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/prompt-composition/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md: "Document owner reassignment with active status and the supervised-session refusal."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Align live workflow validation and document open obligations before closure."
  src/coga/resources/templates/coga/bootstrap/recurring-promote/promotion.py: "Refuse invalid or blocked tickets and active tickets past their first step."
  src/coga/resources/templates/coga/bootstrap/recurring-promote/ticket.md: "Document which tickets the promotion command refuses."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/SKILL.md: "Remove the `--idle-hours` option."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/ticket/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/coga.toml: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/recurring/address-pr-comments/ticket.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/recurring/blackboard-size/ticket.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/recurring/phone-home/ticket.md: "`tickets_in_progress` leaves the measured property list (derived from VALID_STATUSES)."
  src/coga/resources/templates/coga/recurring/skill-update/ticket.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/ticket.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/validate.py: "Remove the stuck-in-progress heuristic and idle_hours plumbing; invalid-status names the lifecycle migration for `in_progress`."
  src/coga_edge/megalaunch.py: "Validate and chain on active. Record draft or paused activation before spawn."
  src/coga_edge/migrate_in_progress.py: "Preview or atomically rewrite legacy status, preserving step, formatting, and line endings."
  src/coga_edge/validate_drift.py: "Remove the stuck-in-progress classification and `--idle-hours` pass-through."
  tests/test_atomicio.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_blocker_reminders.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_clean_install_harness.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_commands.py: "Exercise active bump, rewind, and unblock behavior."
  tests/test_compose.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_done_marker_emission.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_dream_validate_drift.py: "Remove --idle-hours expectations."
  tests/test_launch.py: "Launch writes no start status, log line or post."
  tests/test_launch_auto.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_launch_script.py: "Check invalid-status and schema refusals before execution, chaining, and unblock behavior."
  tests/test_log_retention.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_mark.py: "Drop the mark_in_progress import and its manual flip."
  tests/test_megalaunch.py: "Activation logged with no start write; drop redundant in_progress resume tests."
  tests/test_migrate_in_progress.py: "Check dry run, scoped apply, idempotence, and byte preservation with CRLF."
  tests/test_migrate_step_scripts.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_notification_messages.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_open_pr.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_owner.py: "Drop tests for the removed in_progress gates and --assist-stopped."
  tests/test_recurring.py: "Check delegate enter and exit, unchanged ticket bytes before completion, and recurring lifecycle behavior."
  tests/test_recurring_autofix.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_recurring_shims.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_repl_supervisor.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_runner.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_smoke.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_step_scripts.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_telemetry.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_ticket.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_ticket_enter_exit.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_validate.py: "Replace the stuck-in-progress test with an invalid-status migration-hint test."
  tests/test_views.py: "Fixtures and assertions use `active` where they used `in_progress`."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 35165951698ca89c7f64b543b39ac6443e7bfe31
  base: fcfa377e8338f8321b85a460b8360a38c706bc05
  detail: >-
    Codex reviewed the full diff against the recorded base and traced agent
    and script entry points, step transitions, recurring delegation,
    notifications and migration failures. Codex did not participate in the
    implementation session. It resolved rebase conflicts, restored admission
    validation, made migration writes atomic and byte-preserving, and updated
    two delegate tests added on main that mocked the deleted start writer.
    The resulting head was reviewed and passed the full Linux suite.
checks:
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 35165951698ca89c7f64b543b39ac6443e7bfe31
    base: fcfa377e8338f8321b85a460b8360a38c706bc05
    detail: >-
      Pop!_OS 24.04 LTS (Linux 7.2.15), Python 3.12.12, with TMPDIR in a
      disposable directory under /tmp. 3301 passed, 29 skipped, 0 failed
      in 175.71 seconds. The available Python 3.11 has no pytest environment.
  - command: >-
      git archive HEAD coga docs/contexts docs/README.md README.md
      into a disposable Git repo, then with PYTHONPATH pointing to this
      checkout run .venv/bin/python -m coga.cli validate --json before and
      after .venv/bin/python -m coga_edge.migrate_in_progress --apply
    status: passed
    head: 35165951698ca89c7f64b543b39ac6443e7bfe31
    base: fcfa377e8338f8321b85a460b8360a38c706bc05
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12. Dry run and apply both matched the
      25 invalid-status findings. Verified only the status bytes changed and
      one audit line was added per ticket. Validation exited 0 after apply
      with 78 warnings. A second apply made no changes.
  - command: >-
      PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --task
      remove-the-in-progress-status --json
    status: passed
    head: 35165951698ca89c7f64b543b39ac6443e7bfe31
    base: fcfa377e8338f8321b85a460b8360a38c706bc05
    detail: >-
      Applied the migration with --path to the live review ticket. Scoped
      validation exited 0 before handoff. The remaining 25 legacy tickets
      match the repository-wide validation errors and migration preview.
  - command: git diff --check origin/main HEAD
    status: passed
    head: 35165951698ca89c7f64b543b39ac6443e7bfe31
    base: fcfa377e8338f8321b85a460b8360a38c706bc05
    detail: "No whitespace errors."
  - command: native Windows/macOS full suite
    status: not-run
    detail: "Deferred to release under coga-dev/testing."
```
