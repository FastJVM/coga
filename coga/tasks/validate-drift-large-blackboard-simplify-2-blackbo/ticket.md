---
title: 'validate-drift: large-blackboard — simplify-2 blackboard over threshold'
status: done
owner: nicktoper
created: 2026-12-07 13:29
workflow:
  name: brief-for-human
  steps:
  - name: brief-and-hand-off
    assignee: agent
  - name: human-executes
    assignee: owner
  - name: verify-read-only
    assignee: agent
agent: claude
---

## Description

validate-drift: large-blackboard

Delete the merged branch `coga/simplify-2-dissolve-coga-edge-into-ticket-and-sk` locally and on `origin`, so Dream's Retro pass can harvest and delete the done ticket `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code`. Done when the branch is absent from both `git for-each-ref refs/heads` and `git ls-remote --heads origin`.

Dream (period 2026-W50) filed this because that ticket's blackboard exceeded the 32.0 KiB warning threshold while it was active. It has since finished and merged in PR #1339. Do not trim its blackboard: the size remedy in `coga/blackboard` is for live tickets only. Do not use `coga retire`, which would skip Retro.

The `large-blackboard` warning in `coga validate --json` persists until Retro deletes the ticket. That is expected, does not keep this ticket open, and is not an accepted-warning decision, so no context needs recording. Other flagged tickets are out of scope.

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

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Brief (brief-and-hand-off, 2026-12-20)

**Finding: the ticket's premise is stale.** `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code`
is `status: done` (merged in PR #1339, events.log 2026-12-09). `coga validate --json`
still flags it (33.2 KiB; the biggest section is `## PR` at about 20 KiB). Per `coga/blackboard` "Size and
its remedy" (lines 144-147) the remedy is **for live tickets only**: a flagged done
ticket is not trimmed. Its `## Dev` branch `coga/simplify-2-dissolve-coga-edge-into-ticket-and-sk`
still exists locally and on `origin` (it is merged into main), so it counts as a **live checkout**
(Dream ticket lines 287-298): the ticket is **retirement debt**, not a trim target
and not Retro input.

**Goal:** delete the merged branch so Retro can harvest and delete the done ticket.
Do not trim its blackboard.

**Ordered steps (owner):**
1. Confirm the branch has nothing unique: `git log main..coga/simplify-2-dissolve-coga-edge-into-ticket-and-sk`
   (it should be empty; `git branch --merged main` already lists it).
2. Delete the branch (route chosen by the owner, 2026-12-23; `coga retire` rejected
   because it skips Retro):
   `git branch -d coga/simplify-2-dissolve-coga-edge-into-ticket-and-sk`
   `git push origin --delete coga/simplify-2-dissolve-coga-edge-into-ticket-and-sk`
   Then leave the ticket for Dream's next Retro pass.
3. Share the result through ordinary Git (no PR is required for this ticket).

**Executed 2026-12-23 (at the owner's request):** steps 1 and 2 are done. The branch tip
`4dabd8b9a21b3f7d961d80ddb15be8f1de96030c` was confirmed an ancestor of `origin/main`, then
the branch was deleted locally and on `origin`; both checks came back empty.

**Verified 2026-12-23 (verify-read-only): matches the task.** The branch is absent from
`git for-each-ref refs/heads` and from `git ls-remote --heads origin` (exit 0, 144 heads
listed). Tip `4dabd8b9a` is an ancestor of `origin/main`, so no commits were lost. The done
ticket is still in place for Dream's Retro pass.

**Outward-facing action:** deleting the remote branch. Its commits are all in `main`.

**Done check (verify-read-only):** the branch is absent from `git for-each-ref refs/heads`
and `git ls-remote --heads origin`. The warning may remain until Retro runs.

**Out of scope:** `skills/03-fold-skills-into-contexts-...` (83.4 KiB, also done) is
flagged too. It falls under the same done-ticket rule and is not in this ticket's member list.
