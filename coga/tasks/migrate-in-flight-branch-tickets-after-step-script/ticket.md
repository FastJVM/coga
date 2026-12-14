---
title: Migrate in-flight branch tickets after step scripts merge
status: done
owner: nicktoper
created: 2026-11-26 23:33
workflow:
  name: direct/body
  steps:
  - name: execute
    contexts:
    - coga/steps/direct/body
    assignee: agent
agent: claude
---

## Description

After `run-a-workflow-step-script-that-publishes-only-the` is merged, bring
the checkout to the fetched revision of `main` containing that change.

1. Run `python -m coga_edge.migrate_step_scripts` from that revision. Confirm
   the report selects the live Dream ticket on
   `coga/let-dream-retro-handbacks-main`. Resolve any reported conflicts.
2. Run the same command with `--apply` to publish the migrated tickets.
3. Fetch again. Verify that the selected Dream ticket is at PR publication,
   that its code branch's diff contains only the implementation and tests,
   and that a second dry run has no tickets to migrate. Record the published
   commit and the verification results.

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

## Outcome (2026-12-11, attended)

- Checkout at `origin/main` `59a6e8a11`, which contains the step-script work
  (PR #1293). The migration now runs as
  `coga launch bootstrap/migrate-step-scripts`; `coga_edge` is gone.
- Dry run exited 1: `let-dream-retro-handle-period-tickets-that-were-ne` on
  `coga/let-dream-retro-handbacks-main` (`d541a4277`): "both the base and
  branch changed ticket state". No other ticket needs migrating.
- Cause: the base copy is already `done`. A different implementation of the
  same ticket shipped as PR #1294 (branch `...-72379e`, merge `d8e42057f`,
  2026-11-29). The branch copy (`in_progress`, step 4, reviewed `194f25638`)
  is an alternative implementation that never had a PR, and its Retro skill
  path has since moved into contexts.
- Owner decision: option 1. Keep main's `done`. Do not apply the migration or
  publish the branch, and keep `coga/let-dream-retro-handbacks-main` only as
  history. `--apply` was not run because nothing remains to publish, so no
  migration commit exists. The owner did not ask for a follow-up ticket.
- A second dry run reports the same conflict, which is expected: the branch
  ref still exists. Deleting that branch would clear the report.

## Retro

status: processed
skill: retro/done-ticket
result: knowledge-pr
title: New context: an abandoned branch blocks migrate-step-scripts until deleted
