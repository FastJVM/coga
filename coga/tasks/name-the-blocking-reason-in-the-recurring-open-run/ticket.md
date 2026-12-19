---
title: Name the blocking reason in the recurring open-run skip alert
status: active
owner: nicktoper
created: 2026-12-18 10:27
agent: claude
contexts:
- coga/recurring
- coga-dev/principles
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
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
step: 2 (peer-review)
---

## Description

When a recurring sweep skips a template because its run ticket is still open, `_report_open_run` (`src/coga/recurring_runner.py`) posts "<slug> is blocked; the sweep creates no new run until a human finishes or deletes it". `run_status` (`src/coga/recurring.py`) adds detail only for a pending exit handoff, so a blocked run's alert gives no cause.

### Evidence

In solarmonero (Dec 9–18), `recurring/blocker-reminders` was blocked by the runner after its frozen `ticket.py` hit `ModuleNotFoundError: No module named 'coga_edge.blocker_reminders'`. The run's `## Blockers` ask records only `ticket.py exited 1`; the error text is only in its `events.log`. Every daily sweep alerted "is blocked" for 9 days, which nobody could act on without opening the files.

### Wanted

- The open-run skip alert (and log line detail) names why the run is stuck: for a blocked run, its oldest unresolved `## Blockers` ask.
- When the runner blocks a run because `ticket.py` exited non-zero, the recorded ask carries the script's failure line (the same text `events.log` gets), not just the exit code.
- No new detection or diagnosis of stale edge code (fail loud, keep it simple: `coga-dev/principles`). Update `coga/recurring/scheduling` with the alert contract and add tests in `tests/test_recurring*.py`.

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

## Dev

branch: coga/name-the-blocking-reason-in-the-recurring-open-r
base: main
remote: origin

## Implementation notes

- `run_status` (`src/coga/recurring.py`) now returns `Open ask: <oldest open
  ## Blockers reason>` for a blocked run, then any pending exit handoff. Both
  the scan path and `run_recurring_named` use it, so `_report_open_run`
  (`src/coga/recurring_runner.py`) gets the ask for the alert and appends it
  to the outcome reason: `skipped (open run (blocked): Open ask: ...)`. The
  `open run (<status>)` prefix is unchanged, so autofix's `_SWEEP_PROBLEM`
  regex and older greps still match.
- `run_script_chain` (`src/coga/launch_script.py`) now returns
  `last_line(stderr_tail)` as `stop_reason` when `ticket.py` exits non-zero.
  `_exit_failed_script` passes it on as `LaunchBail.reason`, and
  `_unfinished_reason` already formats `ticket.py exited <n>: <detail>`. The
  line is the last line of the text `events.log` records. Side effect:
  `coga launch` prints that line once more in red after "Script exited with N."
- No stale-edge-code detection was added.
- `coga validate --json` errors come only from the unrelated
  `idle-repo-issue` ticket (legacy `skills:` workflow keys), which predates
  this change.

## PR

```yaml
title: Name the blocking reason in the recurring open-run skip alert
author: claude
author_evidence: Implement step ran in a Claude Code session (claude-opus-5-5) under coga megalaunch.
head: 1f86490f11b0c4fbcee8930ec71ae430298d35d6
base: 435489e66e4ad6576df5d2be23f1fe3069f488b0
depth: skim
rationale: >-
  Bounded change to alert and blocker-ask wording plus one stop_reason value. Read the
  description for the outcome-line format change, which makes existing
  `skipped (open run (blocked))` greps match only as a prefix.
implementation: >-
  run_status returns a blocked run's oldest open ## Blockers ask, and _report_open_run adds
  it to the alert and the outcome reason. run_script_chain returns the last line of a failed
  ticket.py's stderr tail as stop_reason, so the runner's ask reads
  `ticket.py exited <n>: <failure line>`.
deviations: >-
  None. No stale-edge-code detection was added.
limitations: >-
  `coga launch` of a failing stateful ticket.py now prints the failure line once more (red)
  after "Script exited with N.". Native Windows/macOS verification is deferred to release.
  Ran on Python 3.12.12, not the 3.11 floor.
files:
  src/coga/recurring.py: run_status names a blocked run's oldest open ask.
  src/coga/recurring_runner.py: Open-run outcome reason carries the detail.
  src/coga/launch_script.py: A failed ticket.py's failure line becomes the chain stop reason.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: Owns the open-run alert contract.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: Overview summary linking the alert contract.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: ticket.py failure ask now includes the failure line.
  tests/test_recurring.py: >-
    New end-to-end test of the ticket.py crash ask and skip alert, a run_status unit test,
    and updated outcome-line assertions.
  tests/test_recurring_enter_exit.py: Outcome-line assertion now expects the open ask.
review:
  reviewer: claude
  kind: self
  status: passed
  head: 1f86490f11b0c4fbcee8930ec71ae430298d35d6
  base: 435489e66e4ad6576df5d2be23f1fe3069f488b0
  detail: >-
    Self-review by the implementing session. Independent review is left to the
    workflow's review step.
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 1f86490f11b0c4fbcee8930ec71ae430298d35d6
    base: 435489e66e4ad6576df5d2be23f1fe3069f488b0
    detail: 3186 passed, 27 skipped in 219s (Linux, Python 3.12.12).
  - command: .venv/bin/coga validate --json
    status: failed
    head: 1f86490f11b0c4fbcee8930ec71ae430298d35d6
    base: 435489e66e4ad6576df5d2be23f1fe3069f488b0
    detail: >-
      Errors only on the unrelated idle-repo-issue ticket (legacy `skills:` workflow keys,
      which predate this change). None come from files this change touches.
```

