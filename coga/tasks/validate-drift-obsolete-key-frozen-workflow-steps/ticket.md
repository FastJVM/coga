---
title: 'validate-drift: obsolete-key — frozen workflow steps carry the legacy checkout
  key'
status: active
owner: nicktoper
workflow:
  name: brief-for-human
  steps:
  - name: brief-and-hand-off
    assignee: agent
  - name: human-executes
    assignee: owner
  - name: verify-read-only
    assignee: agent
step: 2 (human-executes)
agent: claude
---

## Description

validate-drift: obsolete-key

Filed by Dream 2026-W48 (run 20261123T224856Z), Phase 1 validate-drift. 97 `obsolete-key` warnings ("workflow step #N ignores its legacy checkout key") across 20 tickets whose frozen workflow snapshots carry the `checkout:` key. Worker remediation: "Review obsolete configuration locally. Leave frozen workflow snapshots intact."

Context: the warning comes from the validator on the plain-Git migration branch (PR https://github.com/FastJVM/coga/pull/1279, owner v1/03-use-git-like-everyone-remove-coga-s-publication-ab), which drops the per-step checkout key; main's validator does not emit it. v1/03's design says not to rewrite live snapshots.

Members this run: add-the-megalaunch-dependency-resolution-append-lo, correct-script-tickets-on-which-supervisor-variabl, decide-the-two-open-questions-left-by-the-checkout (since deleted on main by this run's Retro), decide-where-the-google-helper-skills-read-their-c (since deleted on main by this run's Retro), fix-the-google-skills-dead-helper-invocation-paths, fix-the-readme-windows-walk-findings-left-unowned (since deleted on main by this run's Retro), fix-the-windows-aws-walk-step-and-add-the-v1-14-at, maintain-ticket-blackboards (since deleted on main by this run's Retro), name-clone-scoped-recurring-scripts-among-the-scru, refresh-the-v1-microkernel-task-readmes-after-the, stop-megalaunch-when-an-agent-fails-to-start (since deleted on main by this run's Retro), update-the-testing-topic-known-failure-note-on-the (since deleted on main by this run's Retro), v1/01-urgent-roll-out-the-04b-edge-shims-on-this-repo-s-blocker, v1/03-use-git-like-everyone-remove-coga-s-publication-ab, v1/04-script-or-agent-one-executor-model-and-one-launch, v1/microkernel/13-move-ticket-authoring-to-a-command-ticket, v1/microkernel/14-move-skill-management-to-command-tickets, v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl, v1/microkernel/17-move-autoclose-to-the-edge, warn-when-coga-delete-or-coga-retire-leaves-a-live. `coga validate --json` is the live member list; membership is not copied between runs.

Decision needed: accept the warning on frozen snapshots (and possibly stop emitting it for them), or another remedy. Completion rule: this ticket stays open until the class is empty or the decision is recorded. Before closing with accepted warnings remaining, preserve the tag line `validate-drift: obsolete-key`, the decision, rationale and scope in the appropriate context (e.g. coga/workflows or coga-dev/current-direction) so later Dream runs can apply it after this ticket retires.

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

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Brief for the owner (2026-12-24)

**Goal.** Decide what happens to the `obsolete-key` warnings on frozen
`checkout:` keys, so Dream stops carrying the class as undecided.

**Current state** (`coga validate --json`, main at bfb1a49d0). 48 warnings on
9 tickets, down from 97 on 20. PR #1279 merged 2026-11-24, so main now emits
the warning (`src/coga/validate.py:1140`). No shipped workflow declares the key,
so new tickets do not get it.
- 7 done: add-the-megalaunch-dependency-resolution-append-lo,
  correct-script-tickets-on-which-supervisor-variabl,
  fix-the-google-skills-dead-helper-invocation-paths,
  fix-the-windows-aws-walk-step-and-add-the-v1-14-at, v1/microkernel/13, 14, 16
- 1 canceled: v1/microkernel/17
- 1 live: v1/04-script-or-agent-one-executor-model-and-one-launch (blocked, step 2)

The terminal tickets are still on disk after the W52 Dream PRs; why Retro has
not deleted them was not checked.

**Options**
- A (agent recommendation): delete the `if "checkout" in step:` block. The key is
  ignored and snapshots must stay intact, so the warning asks for nothing.
  Costs a small code PR; stale keys become invisible. No context entry needed
  once the class is empty.
- B: accept the warnings and record that in `coga-dev/current-direction`.
  No code change; the warnings stay until the 9 tickets are gone.

**Steps**
1. Choose A or B.
2. A: create a `code/*` ticket for the deletion and merge its PR. Keep this
   ticket open until then. B: add an "In force" entry containing the exact line
   `validate-drift: obsolete-key`, the decision, the rationale, and the scope
   (only "workflow step #N ignores its legacy checkout key" on frozen
   snapshots), then merge it.
3. Report the result here and run `coga bump` on this ticket.

**Irreversible action.** None in A or B; both revert through Git. Do not edit
the frozen snapshots or delete tickets just to clear the warnings.

**Done check.** A: `coga validate --json` shows no "legacy checkout key"
message. B: the tagged entry is on main and covers every remaining member.
Other `obsolete-key` messages (`scope: repo`, `launch_generation`,
`period_generation`) are outside both options.
