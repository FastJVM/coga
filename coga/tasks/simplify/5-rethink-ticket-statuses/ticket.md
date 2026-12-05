---
title: 5 Rethink ticket statuses
status: draft
owner: nicktoper
contexts:
  - coga-dev/principles
  - coga/lifecycle
  - coga/megalaunch
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
  - name: review-design
    skills: []
    assignee: owner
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
step: 1 (design)
---

## Description

Rethink the ticket status set (draft, active, paused, blocked, done, canceled) and what each one means to the CLI, megalaunch and humans, so expressing 'not ready yet', 'ready to run' and 'waiting on a human' needs no status juggling.

## Context

### Problems observed (2026-12-04)

- **`draft` means two things.** It is both "still being written" and "written
  but not started". Tickets filed complete from a `coga chat` session stayed
  `draft`, and a bare `coga megalaunch simplify` would have skipped all of
  them (the sweep runs only `active` and `blocked`). They had to be
  activated by hand with `coga mark active`; only `coga pick` activates as it
  launches.
- **No way to say "not ready, design pending".** `coga block` refuses a
  `draft`, so parking `simplify/4-design-git-handling-of-ticket-state` took
  `coga mark active` then `coga block`: activating a ticket only to stop it.
  `blocked` is meant for a concrete question, not "owner still has to think".
- **No way back to `draft`.** `coga mark` allows only active / paused /
  done / canceled. Returning ticket 4 to draft took cancel + delete +
  recreate, leaving canceled/deleted lines for the same slug in the log.
- **Overlapping waiting states.** `paused` (human pause, recurring watchdog
  pause, timed-out session) and `blocked` (open ask) both mean "not running,
  needs someone"; megalaunch and recurring each special-case them.
- History: `in-progress` was already removed (see the earlier
  `remove-the-in-progress-status` work); status is the "who is working"
  signal and there is no lock, per `coga/architecture`.

### Questions for design

- Which states does a human actually need to see and set?
- Should creation produce a ready ticket by default, with "draft" only for
  explicitly incomplete ones?
- One "waiting on a human" state with a reason, instead of `paused` and
  `blocked`?
- Impact on megalaunch selection, recurring run handling (see
  `simplify/1-simplify-recurring-around-copied-run-tickets`), `coga status`,
  validation and existing tickets (migration).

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

## Origin

Filed from a `coga chat` session (2026-12-04) at the owner's request, after
activating tickets 1-3 and parking ticket 4 required status juggling.
