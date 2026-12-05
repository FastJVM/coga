---
title: 3 Write ticket events to the ticket's own log
status: draft
owner: nicktoper
contexts:
- coga-dev/principles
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

When an event belongs to a ticket, `logfile.append_log` appends it to `<ticket dir>/events.log` instead of the shared `coga/log.md`. `git/ticket-exit` and `git/recurring-exit` already publish a ticket's attachments with its state, so the ticket log reaches the base in the step-exit commit, with no carry and no merge. Retiring or deleting a ticket first moves its `events.log` to `coga/log/retired/<ref>.log`, so its history survives. One checkout writes a ticket log at a time. As a backstop, a publish refuses when the remote's copy is not a prefix of the local one. Every reader collates ticket logs (`coga/tasks/**/events.log`), retired logs, session logs (`coga/log/*.log`, ticket 4) and the frozen legacy `coga/log.md`. Readers to switch: `last_activity_map`, `views.last_updated_map`, `task_log_lines` (`coga show`), `iter_log_messages` and its reverse variant, `usage.load_records`, recurring's paused-provenance scan, `recurring_activity.check_activity`, and `coga_edge.phone_home`. Done when ticket events land only in the ticket log, `coga show`, `coga usage` and `coga status` report the same as before, a retired ticket's usage still counts, a branch round trip leaves no dirty log file, and `coga/git` "Shared audit log" and `coga/usage` describe the new layout in the same PR.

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

### Group

Read `coga/tasks/simplify/log/README.md` first. It records the owner's decisions, the reader inventory and the ticket order. Cite code by module and symbol, not line numbers.

### Pointers

- `logfile.append_log` is the only writer. Every caller passes a ref. A ref with no ticket directory (bootstrap targets, `system`) goes to ticket 4's session log. Recurring ledger lines go to ticket 2's ledger, matched by message because `recurring/<name>` is also a period ticket's ref.
- Lines written after a ticket's final exit (usage, `script exited`, slack, owner, unblock) are published by ticket 4's session-end publish, not here. Leave them in `events.log`.
- The paused-provenance scan and idle detection change behavior. Test them on the collated view, including a period whose pause line is in a retired log.
- Preserve record boundaries: keep bytes opaque, and never fuse a line onto an unterminated last record (`logfile.parse_events`, `test_iter_log_messages_reverse_handles_a_missing_trailing_newline`).
- Collating many files must stay cheap for `coga status`. Read one ticket's log when the caller knows the ticket.
- Check that `git/ticket-exit` publishes `events.log` and that `commit_code` never commits it to the code branch.
- `coga/git` (cited: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md`) is edited here, so it is not attached.

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.
