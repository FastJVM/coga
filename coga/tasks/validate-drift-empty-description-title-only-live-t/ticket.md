---
title: 'validate-drift: empty-description — title-only live tickets'
status: active
owner: nicktoper
created: 2026-12-29 17:17
agent: claude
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
---

## Description

validate-drift: empty-description

Filed by Dream run recurring/dream, period 2026-W53, Phase 1 validate-drift (human-needed). Member this run: `add-a-default-agent-in-toml`, whose `## Description` is empty, so its intent cannot be recovered from the repo.

Worker remediation: only the author can say what the title meant. Ask the owner to write the description in their own words, or to cancel the ticket with a recorded reason when the intent is lost. Do not infer a description from the slug, and never cancel a ticket merely to clear this warning.

`coga validate --json` is the live member list; membership is not copied between runs. Keep this ticket open until the class is empty or the decision is recorded. Before closing with accepted warnings remaining, preserve the tag line `validate-drift: empty-description`, the decision, its rationale and its scope in the appropriate context.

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

Optional ## Blockers, ## Blocker reminders and ## Blocker checks are
CLI-maintained. Preserve blocker IDs, timestamps, actor names, resolved
answers, reminder fingerprints with last_reminded timestamps, and ask keys
with last_checked timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Brief for the owner (checked 2027-01-01)

**Goal.** Settle the one live `empty-description` warning:
`add-a-default-agent-in-toml` (title "add a default agent in toml", owner
nicktoper, created 2026-12-26, `workflow: null`). `coga validate --json`
reports no other issue. The ticket has only its title, and its log only the
creation entry. Only its author can say what it meant.

**Fact that may jog memory, not an inference of intent.** A top-level
`default_agent` key already exists: commit `b6db4b68e` (2026-10-14), before the
ticket was created. It works in `coga.toml` and `coga.local.toml` (local wins),
and the shipped `coga.toml` has it commented out. The ticket may mean something
else, so this alone does not justify canceling.

**Steps (human).**
1. Decide whether you remember what the ticket was for.
2. Do one of:
   - **Remembered, still wanted:** write it in your own words under
     `## Description` in `coga/tasks/add-a-default-agent-in-toml/ticket.md`.
     It also needs a workflow before it can launch; that is separate from this
     warning.
   - **Intent lost, or no longer wanted:**
     `coga mark canceled add-a-default-agent-in-toml --message "<actual reason>"`.
     "Clears the warning" is not a valid reason.
   - **Keep it title-only for now:** record the tag line
     `validate-drift: empty-description`, the decision, rationale and scope in
     the appropriate context before closing this ticket. The warning remains.
3. Run `coga validate --json`, note the choice here, then
   `coga bump validate-drift-empty-description-title-only-live-t`.

**Irreversible action.** Canceling: `canceled` is a terminal status. Writing a
description is an ordinary, revertible edit.

**Done check.** `coga validate --json` has no `empty-description` issue, or the
accepted-warning decision is recorded in a context with the tag line. The
`verify-read-only` step re-runs this and compares it with the choice noted here.

No live action was taken in this step; the member ticket is untouched.
