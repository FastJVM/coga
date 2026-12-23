---
title: Canceling a recurring run leaves its job on hold
status: active
owner: nicktoper
created: 2026-12-22 11:43
agent: claude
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
    assignee: owner
step: 2 (peer-review)
---

## Description

Canceling a stuck recurring run does not free its job. The canceled run ticket stays at `coga/tasks/recurring/<name>/`, and every later sweep treats it as an open run and creates no new one, until someone runs `coga delete recurring/<name>`.

`coga mark canceled` says nothing about this, so it is easy to believe the job is running again.

### What happened

In a client repo on Coga 0.4.1, `recurring/blocker-reminders` was blocked from 2026-12-07 by a broken `ticket.py`.

- 2026-12-09: the owner fixed the cause and canceled the run, with the reason "canceled so the next sweep fires".
- 2026-12-10 to 2026-12-17: six sweeps logged `skipped (open run (canceled))`. No reminders went out.
- 2026-12-17: `coga delete recurring/blocker-reminders`. The next sweep ran normally.

### Steps to reproduce

Taken from the code and the log above, not re-run separately.

1. Have a run of a recurring job open at `coga/tasks/recurring/<name>/`.
2. Run `coga mark canceled recurring/<name> --message "..."`.
3. Run `coga recurring` when the job is next due.

Expected: the job gets a new run. Actual: it is skipped as an open run.

### Cause

`existing_run` in `src/coga/recurring.py` removes only a `done` leftover. Its docstring says "Any other existing run, `canceled` included, is open", so this is deliberate today. The skip alert does say a human must finish or delete the run, but a canceled run cannot be finished, and the person canceling is not told.

### Suggested fix

Remove a `canceled` leftover the way a `done` one is removed, keeping its events in the retired log and still respecting a pending exit handoff. If keeping it is intended, have `coga mark canceled` on a recurring run print that the job stays on hold until `coga delete recurring/<name>`, and say so in `coga/recurring`.

### Done when

A test covers a sweep that finds a canceled run, and the docs state the chosen behavior.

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

## Dev

branch: coga/bugs-canceling-a-recurring-run-leaves-its-job-on
base: main
remote: origin

## Handoff

Owner approved in session (2026-12-22): delete canceled runs at the next sweep;
keep the same-period rule. `serviced_period:` is unchanged by a cancel, because
clearing it could repeat partly done work.

`recurring._is_leftover` is the single rule for sweep, named launch and list;
`migrate-recurring-state` repeats it inline. A cancellation takes effect only
once it is on the base, since sweeps read the fetched base. Nothing remains to
implement; peer review is next.

## PR

```yaml
title: Free a recurring job when its run is canceled
author: claude
author_evidence: "Implement session ran in Claude Code (Claude Opus 5.6)."
head: 08c223e7c06974a6637880c15500770adacc4de9
base: 674fdcf0552535481e8e63b81f8077374ffea89c
depth: deep
rationale: "Reverses a documented choice and makes the sweep delete canceled run tickets; independent review has not happened yet."
implementation: "The next sweep or named launch deletes a canceled run like a done leftover and retires its events. A pending exit handoff keeps it open. The list view and migrate-recurring-state follow the same rule."
deviations: "None from the ticket's suggested fix. Also renames TemplateStatus.stale_done to leftover."
limitations: "Canceling does not rerun an already serviced period; use coga recurring launch. Canceling no longer holds a job; disable or park it instead. Tested on Python 3.12.12 only, not the 3.11 floor. Native Windows and macOS checks are deferred to release."
files:
  docs/contexts/coga-dev/internals/recurring-admission/SKILL.md: "State the new leftover rule for scan admission."
  src/coga/commands/recurring.py: "Help text names canceling as a way to clear an open run."
  src/coga/recurring.py: "Share one leftover rule (done or canceled, no pending exit handoff) between the sweep, named launch and list view."
  src/coga/recurring_runner.py: "Messages say leftover run and name canceling as a remedy."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/important/SKILL.md: "Open-run alert wording includes canceling."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md: "Open-run alert wording includes canceling."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/period-task/SKILL.md: "Open-run wording includes canceling."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Owner topic states what canceling a run does, the same-period rule and how to pause a job."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: "Sweep step 1 covers canceled runs."
  src/coga/resources/templates/coga/bootstrap/migrate-recurring-state/ticket.md: "Document that canceled runs are deleted too."
  src/coga/resources/templates/coga/bootstrap/migrate-recurring-state/ticket.py: "Apply the same rule in the migration command."
  src/coga/resources/templates/coga/bootstrap/recurring-list/ticket.py: "Show the leftover's actual status and the new remedy."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Correct the description of recurring runs still on disk."
  tests/test_migrate_recurring_state.py: "Cover deleting a canceled run and update the message."
  tests/test_recurring.py: "Cover canceled runs in the sweep, force, named launch and pending handoff; update old expectations."
  tests/test_views.py: "Follow the stale_done to leftover rename."
review:
  reviewer: none
  kind: none
  status: pending
  detail: "Peer review is the next workflow step."
checks:
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider --durations=2 <files of one group>
    status: passed
    head: 08c223e7c06974a6637880c15500770adacc4de9
    base: 674fdcf0552535481e8e63b81f8077374ffea89c
    detail: "Full suite, all 90 test files split into 8 groups run in parallel: 3282 passed, 27 skipped, 0 failed, matching 3309 collected. Longest group 90s. Pop!_OS 24.04 LTS, Python 3.12.12, TERM=dumb."
  - command: coga validate --task bugs/canceling-a-recurring-run-leaves-its-job-on-hold --json
    status: passed
    head: 08c223e7c06974a6637880c15500770adacc4de9
    base: 674fdcf0552535481e8e63b81f8077374ffea89c
    detail: "ok_count 1, no issues."
```
