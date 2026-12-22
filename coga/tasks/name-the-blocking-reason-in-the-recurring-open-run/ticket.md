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
step: 4 (review)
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

pr: https://github.com/FastJVM/coga/pull/1384
reviewed: 5ce5a4f6370a2a5710c1b772f81f7c22a1f4ff7d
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

## Peer review notes

Codex reproduced two failures on the implementation. A missing blackboard
fence escaped the sweep's unreadable-ticket handling, and a second 300-character
cap cut off the audited exception line in the ask. The fixes keep the read
inside the existing error handler and preserve the already redacted line.
The crash fixture now raises the exception explicitly because a clean checkout
lacks the untracked `src/coga_edge/` namespace directory.

The rebase and merge retained the published implementation as an ancestor.
The resolved tree matches the saved corrections at `1565741e3` exactly.
Checked legacy asks, an absent ask and a pending exit handoff with and
without an ask. The existing `open run (blocked)` substring still matches.
Logs with detail no longer contain the exact `skipped (open run (blocked))`.
Native Windows and macOS checks are deferred to release.

## PR

```yaml
title: Name the blocking reason in the recurring open-run skip alert
author: claude
author_evidence: >-
  The implement session ran Claude Code (claude-opus-5-5) per events.log.
  Codex made corrections during peer review.
head: 5ce5a4f6370a2a5710c1b772f81f7c22a1f4ff7d
base: 3288a23b34edaafb9c9ce85c601cdb876aa2f537
depth: deep
rationale: >-
  Repository validation fails on an unrelated frozen workflow. The base validator
  reported the same issues. The full Linux suite and scoped validation passed.
implementation: >-
  Sweeps and named launches include the oldest unresolved ask in a blocked
  run's skip alert and log, followed by any pending exit handoff. A failed
  ticket.py supplies the last nonempty line from its redacted stderr report
  to the runner's ask. A silent failure retains the exit code alone.
deviations: >-
  None. No stale-code detection or inference from historical logs.
limitations: >-
  Session log reasons retain their 300-character limit. A stateful script
  failure can print the final stderr line again after the exit code.
  Existing asks are unchanged. Native Windows and macOS checks are deferred
  to release. Python 3.11 coverage was focused.
files:
  src/coga/recurring.py: "Read the oldest open ask inside the existing unreadable-ticket handler."
  src/coga/recurring_runner.py: "Log skip details and preserve the audited line in the blocker ask."
  src/coga/launch_script.py: "Pass the failure line to the caller as the script stop reason."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: "Specify skip alerts and log details."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Link the alert contract from the lifecycle overview."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Explain script failures with and without stderr."
  tests/test_recurring.py: >-
    Exercise the audited failure, next sweep, named launch, blocker selection,
    malformed blackboard and long exception line.
  tests/test_recurring_enter_exit.py: "Verify the open ask survives worktree publication."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 5ce5a4f6370a2a5710c1b772f81f7c22a1f4ff7d
  base: 3288a23b34edaafb9c9ce85c601cdb876aa2f537
  detail: >-
    Codex reviewed the full base-to-head diff in a separate session from Claude,
    traced sweep and named launch, stderr redaction, blocker parsing and autofix
    compatibility, and reviewed the final diff again. Codex authored and checked
    the review fixes for unreadable blackboards, truncated asks and a fixture
    dependent on a local namespace directory. No unresolved findings.
checks:
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 5ce5a4f6370a2a5710c1b772f81f7c22a1f4ff7d
    base: 3288a23b34edaafb9c9ce85c601cdb876aa2f537
    detail: >-
      Pop!_OS 24.04 LTS Linux, Python 3.12.12. 3188 passed, 27 skipped,
      0 failed in 237.58s.
  - command: >-
      PYTHONPATH=$PWD/src "$TMPDIR/py311/bin/python" -m pytest -q -p no:cacheprovider
      tests/test_recurring.py tests/test_launch_script.py -k 'unreadable_blackboard or audited_exception_line or oldest_open_ask or skip_alert_names or failed_script or long_script_traceback or pending_exit_handoff or ticket_py_failed'
    status: passed
    head: 5ce5a4f6370a2a5710c1b772f81f7c22a1f4ff7d
    base: 3288a23b34edaafb9c9ce85c601cdb876aa2f537
    detail: >-
      Pop!_OS 24.04 LTS Linux, Python 3.11.15 in a clean export of tracked
      sources and tests. 11 passed, 0 skipped, 0 failed, 325 deselected in 1.77s.
  - command: PYTHONPATH=$PWD/src .venv/bin/coga validate --task name-the-blocking-reason-in-the-recurring-open-run --json
    status: passed
    head: 5ce5a4f6370a2a5710c1b772f81f7c22a1f4ff7d
    base: 3288a23b34edaafb9c9ce85c601cdb876aa2f537
    detail: "Pop!_OS 24.04 LTS Linux, Python 3.12.12. One ticket passed with no issues in 0.14s."
  - command: PYTHONPATH=$PWD/src .venv/bin/coga validate --json
    status: failed
    head: 5ce5a4f6370a2a5710c1b772f81f7c22a1f4ff7d
    base: 3288a23b34edaafb9c9ce85c601cdb876aa2f537
    detail: >-
      Pop!_OS 24.04 LTS Linux, Python 3.12.12. 153 OK, 57 warnings, 5 errors in
      0.53s. All errors are on idle-repo-issue (four obsolete skills keys and
      missing step instructions). Running PYTHONPATH="$TMPDIR/base/src"
      .venv/bin/coga validate --json with origin/main sources produced the
      identical 62 issues in 0.73s.
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 5ce5a4f6370a2a5710c1b772f81f7c22a1f4ff7d
    base: 3288a23b34edaafb9c9ce85c601cdb876aa2f537
    detail: "No whitespace errors."
```
