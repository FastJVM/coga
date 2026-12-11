---
title: 11 Migrate draft and paused tickets to the new status set
status: active
owner: nicktoper
created: 2026-12-08 21:47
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

Migrate existing tickets to the status set that
`simplify/5-rethink-ticket-statuses` introduces (`active`, `blocked`, `done`,
`canceled`). Every `draft` becomes `active`, with or without a workflow. Every
`paused` becomes `blocked` with the reason "migrated from paused". `step:` is
kept. Done when the migration lists affected tickets by default, rewrites
them with an explicit apply flag, has tests, and this repo's own tickets are
migrated and committed.

## Context

- Depends on `simplify/5-rethink-ticket-statuses`: run it only once the new
  status set has landed.
- Use whatever shape one-shot migrations have when this starts.
  `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code` is moving
  `coga_edge.migrate_in_progress` (list by default, `--apply` to rewrite) into
  a `bootstrap/migrate-in-progress` command ticket. Follow the shape it lands
  on.
- `simplify/9-delete-the-one-shot-migrations-after-migrating-e` deletes
  one-shot migrations once every repo has run them. Coordinate so this one
  is included in or follows that plan.
- Split out of ticket 5 at the owner's request (2026-12-08).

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

branch: coga/simplify-11-migrate-draft-and-paused-tickets-to-
base: main
remote: origin

## Implement handoff (2026-12-10)

Owner decisions (attended implement session, 2026-12-10):
- Shape: new packaged command ticket `bootstrap/migrate-removed-statuses`,
  modeled on `migrate-in-progress` (report by default, `--apply`, `--path`).
- Include parked `_`-prefixed trees (90 of the 110 affected tickets here).
- Hook it into the simplify/13 format bridge. The bridge detects
  `draft`/`paused` only on discovered tickets (no extra walk). The worker
  it runs also rewrites parked trees.

Done:
- simplify/5 evaluator finding #5 is resolved: a stepped ticket with no
  `agent:` gets `cfg.default_agent()`. Covered by
  `test_apply_backfills_the_default_agent_on_a_stepped_ticket`.
- `paused` gets a `## Blockers` entry from `append_blocker_text`
  (actor `system`, reason "migrated from paused"). No Slack post is sent.
- Tickets are rewritten via `Ticket.render`, like every CLI write. A few
  tickets got YAML re-rendering (list indent, long title wrap) and no value
  changes.
- The repo migration was applied: 110 tickets, including untracked
  `coga/tasks/overnight/`. `coga validate` went from 26 `invalid-status`
  errors to 0, with no `missing-main-agent`. The ticket-state changes are
  left uncommitted for the exit script to publish on the base.
- simplify/9's body now lists the new migration for deletion.
- `run.py rebase` refused on the dirty tree after shelving the live ticket,
  so I restored it with `run.py restore`. No rebase was needed: HEAD already
  contains `origin/main` (160d0da13).

## PR

```yaml
title: Migrate draft and paused tickets to the current status set
author: claude
author_evidence: >-
  Attended implement session run by Claude Opus 5.5 (claude-opus-5-5).
head: 92c33b2b692b4cf1a9ebc86ee86a195aebd55031
base: 160d0da13e0dda6fd161ee8c3f493f1d459cc0d0
depth: deep
rationale: >-
  Adds a ticket-rewriting migration and extends the format bridge, which
  auto-applies and publishes to the base in active repos. No independent
  review yet; peer-review follows.
implementation: >-
  New packaged command ticket bootstrap/migrate-removed-statuses. Lists
  draft/paused tickets (parked trees included); --apply rewrites draft to
  active and paused to blocked with a "migrated from paused" blocker, keeps
  step, backfills the default agent on stepped tickets without one, and logs
  one system event per ticket. The format bridge detects draft/paused on
  discovered tickets and runs the worker with the other migrations.
deviations: >-
  Rewrites use Ticket.render (canonical YAML) rather than the line-surgical
  rewrite of migrate-in-progress, because the paused case edits the blackboard
  and the agent backfill adds a key. CRLF and nonstandard YAML formatting are
  normalized as by any CLI write.
limitations: >-
  Bridge detection ignores parked trees, so a repo whose only draft/paused
  tickets are parked is not auto-migrated until one is unparked or the
  command is run by hand. Windows and macOS not run (per-change Linux tier).
files:
  src/coga/resources/templates/coga/bootstrap/migrate-removed-statuses/ticket.py: The migration worker.
  src/coga/resources/templates/coga/bootstrap/migrate-removed-statuses/ticket.md: Command ticket documentation.
  src/coga/format_bridge.py: Detect draft/paused tickets and run the new worker.
  src/coga/validate.py: Point the invalid-status hint at the new command.
  src/coga/lifecycle.py: Comment names the new migration owner.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: Document the migration.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: Bridge now runs three local migrations.
  docs/contexts/coga-dev/codebase/SKILL.md: Source map names the new command ticket.
  docs/release-notes/removed-statuses.md: Operator release note.
  tests/test_migrate_removed_statuses.py: Worker tests (report, apply, agent backfill, parked, --path, launch).
  tests/test_format_bridge.py: Sweep migrates draft, paused and parked tickets in one commit.
  tests/test_validate.py: Hint assertion names the new command.
  tests/test_migrate_step_scripts.py: Parser-only dispatch covers the new worker.
  tests/packaged_code.py: Register the packaged module for import.
  tests/required_package_resources.txt: Require the new package resources.
  tests/test_packaging.py: Allow the new packaged script.
  tests/test_edge_distribution.py: List the new edge script.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Implement step; independent peer-review is the next workflow step.
checks:
  - command: .venv/bin/python -m pytest -q
    status: passed
    head: 92c33b2b692b4cf1a9ebc86ee86a195aebd55031
    base: 160d0da13e0dda6fd161ee8c3f493f1d459cc0d0
    detail: 3147 passed, 27 skipped (run on the identical uncommitted tree just before commit).
  - command: .venv/bin/coga validate --json
    status: passed
    head: 92c33b2b692b4cf1a9ebc86ee86a195aebd55031
    base: 160d0da13e0dda6fd161ee8c3f493f1d459cc0d0
    detail: After applying the migration, no errors; invalid-status 26 -> 0, warnings unchanged.
```
