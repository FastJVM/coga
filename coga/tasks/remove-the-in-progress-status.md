---
title: Remove the in_progress status
status: active
owner: nicktoper
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: implement
    skills:
    - code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    skills:
    - code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    skills: []
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    skills:
    - code/address-pr-comments
    assignee: owner
step: 2 (peer-review)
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

- Owner follow-up after merge: on the base checkout run
  `python -m coga_edge.migrate_in_progress` (26 live tickets in this repo
  report `invalid-status` under the new code), then `--apply` and commit.
  This ticket itself was migrated with `--path` so `coga bump` could run.
- `validate-drift-stuck-in-progress-in-progress-ticke` tracks a drift class
  this change deletes; the owner can cancel it once this merges.
- The running megalaunch supervisor holds pre-change code in memory; the
  `exit` script returns the checkout to the base, so later queue sessions run
  base code until this merges.
- `ticket-enter run.py rebase` refused (other tickets dirty in the work tree);
  it had saved/reset this ticket and log, which were restored from
  `$COGA_TASK_DATA_DIR/rebase-saved/tmpnide7v56`. No rebase was needed:
  `origin/<base>` == HEAD~1 (df510463e).
- Native Windows/macOS verification deferred to release (coga-dev/testing).

## PR

```yaml
title: Remove the in_progress status
author: claude
author_evidence: >-
  Implement step run by Claude (claude-opus-5-5) in megalaunch session
  28840f88-2d0f-4c70-ab7a-c8a4d77fdba1.
head: c3183472955ce88e820e08c16387c0b578add1eb
base: df510463ebd9753432f12cf6fa5176a75b971ea1
depth: deep
rationale: >-
  Removes a lifecycle status across launch, bump, megalaunch, recurring,
  owner and validate, deletes the launch start notification, the
  stuck-in-progress check and `coga owner --assist-stopped`, and adds a
  ticket migration. Behavior and CLI surface change; inspect the diff.
implementation: >-
  `in_progress` leaves VALID_STATUSES. Launch, the script phase, megalaunch
  and delegated recurring runs no longer write a start status; supervisors
  chain while the ticket stays `active`. Every reader that accepted
  `active`/`in_progress` accepts `active`. A leftover `in_progress` fails
  validate as invalid-status; `python -m coga_edge.migrate_in_progress`
  rewrites it to `active` keeping `step:`.
deviations: >-
  Beyond the listed scope, also removed `coga owner --assist-stopped`, the
  stuck-in-progress validate heuristic with `--idle-hours`, and the unused
  `logfile.last_activity`, because each existed only for `in_progress`.
  Promote-recurring's refusal now keys off step position.
limitations: >-
  Status no longer distinguishes a live session from queued work; nothing
  replaces that signal. The repo's 26 live `in_progress` tickets still need
  the migration on the base after merge.
files:
  coga/recurring/usage-report/ticket.py: "Docs/comments describe `active` instead of the removed `in_progress`."
  coga/skills/coga/usage-report/post/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  coga/workflows/usage-report/post.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  docs/contexts/coga-dev/codebase/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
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
  src/coga/launch.py: "Remove the active→in_progress start write, log line and start post; chain while `active`."
  src/coga/launch_script.py: "Script phase no longer writes `in_progress`; chaining keys off `active`."
  src/coga/lifecycle.py: "Drop `in_progress` from VALID_STATUSES and the status display order."
  src/coga/logfile.py: "Delete `last_activity`, whose only caller was the removed heuristic."
  src/coga/mark.py: "Delete `mark_in_progress`."
  src/coga/recurring.py: "A live recurring task is `active`; dead-sweep orphans are no longer special-cased as resuming."
  src/coga/recurring_runner.py: "Delegated periods log their start instead of writing `in_progress`; finalize from `active`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "Launch writes no status when a step starts."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Owner topic for the status table, bump/rewind rules and the migration."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/period-task/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/prompt-composition/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/bootstrap/recurring-promote/promotion.py: "Refuse `blocked` or `active` past its first step instead of `in_progress`."
  src/coga/resources/templates/coga/bootstrap/recurring-promote/ticket.md: "Document the new promote refusal."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/SKILL.md: "Remove the `--idle-hours` option."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/ticket/SKILL.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/coga.toml: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/recurring/address-pr-comments/ticket.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/recurring/blackboard-size/ticket.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/recurring/phone-home/ticket.md: "`tickets_in_progress` leaves the measured property list (derived from VALID_STATUSES)."
  src/coga/resources/templates/coga/recurring/resolve-conflicts/ticket.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/templates/coga/recurring/skill-update/ticket.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/resources/ticket.md: "Docs/comments describe `active` instead of the removed `in_progress`."
  src/coga/validate.py: "Remove the stuck-in-progress heuristic and idle_hours plumbing; invalid-status names the lifecycle migration for `in_progress`."
  src/coga_edge/megalaunch.py: "Sweep and chain on `active`; no start write; activation logged before spawn."
  src/coga_edge/migrate_in_progress.py: "New bounded migration rewriting live `status: in_progress` tickets to `active` (report, --apply, --path)."
  src/coga_edge/validate_drift.py: "Remove the stuck-in-progress classification and `--idle-hours` pass-through."
  tests/test_atomicio.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_blocker_reminders.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_clean_install_harness.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_commands.py: "Bump/rewind/unblock tests for the `active`-only contract."
  tests/test_compose.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_done_marker_emission.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_dream_validate_drift.py: "Remove --idle-hours expectations."
  tests/test_edge_distribution.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_launch.py: "Launch writes no start status, log line or post."
  tests/test_launch_auto.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_launch_script.py: "Unblock returns to `active` in or out of a session."
  tests/test_log_retention.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_mark.py: "Drop the mark_in_progress import and its manual flip."
  tests/test_megalaunch.py: "Activation logged with no start write; drop redundant in_progress resume tests."
  tests/test_migrate_in_progress.py: "Cover the migration's rewrite, report, apply and --path modes."
  tests/test_migrate_step_scripts.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_notification_messages.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_open_pr.py: "Fixtures and assertions use `active` where they used `in_progress`."
  tests/test_owner.py: "Drop tests for the removed in_progress gates and --assist-stopped."
  tests/test_recurring.py: "Delegated lifecycle without a start write; active orphans; promote refusal cases."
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
  reviewer: none
  kind: none
  status: not-run
  detail: Peer review is the next workflow step.
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: c3183472955ce88e820e08c16387c0b578add1eb
    base: df510463ebd9753432f12cf6fa5176a75b971ea1
    detail: 3274 passed, 29 skipped in 160.46s (Linux).
  - command: .venv/bin/coga validate --json
    status: failed
    head: c3183472955ce88e820e08c16387c0b578add1eb
    base: df510463ebd9753432f12cf6fa5176a75b971ea1
    detail: >-
      Exit 1, expected for this repo until the migration runs on the base -
      26 invalid-status errors, one per live in_progress ticket the migration
      report lists; all other findings are pre-existing warnings.
  - command: native Windows/macOS full suite
    status: not-run
    detail: Release-only per coga-dev/testing.
```
