---
title: Surface ticket state stranded by a killed launch
status: canceled
owner: nicktoper
created: 2026-12-15 15:12
agent: claude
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
    assignee: owner
---

## Description

A supervised launch publishes its Coga state only when the outermost coga process exits (git/session-exit). If that process is killed (terminal closed, SIGKILL, sleep, reboot), nothing publishes and nothing records the end: the ticket's events.log has a 'launched' line with no matching [system] session-end line, and the edited ticket.md stays uncommitted in that clone. Nothing surfaces it until some later coga command in the same clone happens to publish, possibly days later, by which time other clones may have moved the ticket on and the publish is refused (correctly, per the fail-loud direction in simplify/log/4).

Observed 2026-12-15 in magicator2, ticket core/0-gate/bring-the-weekly-full-suite-live-on-aws: a Codex launch at 2026-12-11 15:45 ran for at least six hours (it created GitHub deploy keys and a CloudFormation stack) and was then killed. No session-end line, no session log under coga/log/, no 'coga: session state' commit. The ticket was finished from another clone on 12-14/15. The stranded blackboard, which held facts recorded nowhere else (who created the keys, the key IDs), surfaced only when the owner ran git pull and coga sync four days later, and was reconciled by hand.

Goal: make the stranded state visible early, report-only, without auto-merging (keep the fail-loud decision). Candidate surfaces, to choose in design: (a) at the start of any outermost coga command, detect uncommitted Coga state in this checkout left by a session that has no end record, and print what it is and that 'coga sync' publishes it; (b) coga status and/or coga validate flag a ticket whose events.log has a launch with no session end in this clone. Design must handle: a launch that is legitimately still running (same or another terminal; no lock exists, so the discriminator needs care, e.g. the supervisor's pid or the session id), tickets whose live state is carried on a branch, and a clone that never runs coga again (the second surface is the only one another clone could see, and it cannot see uncommitted files). Out of scope: union-merging logs or blackboards, which simplify/log/4 rejected.

Done when a killed launch's stranded state is reported by the chosen surface(s) on the next coga command in that clone, with a test that simulates a launch killed before session-exit.

## Context

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, stale notes, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal stub has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: active                         # CLI state: active, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
    agent: codex                           # Optional configured main agent; launch supplies the default if absent.
    contexts:                              # Optional knowledge to include in every launch; attach only what is needed.
      - service/retries
    workflow: code/with-review             # Bare reference or null; launch freezes it into the mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow and a non-empty Description must be in place before launch.
Creation with --workflow, or launching with a bare reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          contexts:                        # Optional procedure contexts for this step; else its inline section.
            - coga/steps/code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents launch while it is empty. Actual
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

## Retro

status: processed
skill: retro/done-ticket
result: knowledge-pr
title: New context: a killed launch leaves ticket state in its checkout
