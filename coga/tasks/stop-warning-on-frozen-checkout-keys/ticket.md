---
title: Stop warning on frozen checkout keys
status: active
owner: nicktoper
created: 2026-12-24 19:00
agent: claude
workflow:
  name: code/agent-merge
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
  - name: merge
    assignee: agent
    run: code/merge-pr
step: 2 (peer-review)
---

## Description

The owner chose Option A on validate-drift-obsolete-key-frozen-workflow-steps and requested implementation through merge. Older frozen steps may carry an ignored `checkout:` key. A warning invites people to rewrite snapshots that should stay intact. Accept the loss of visibility for this key only.

Remove the specific `workflow step #N ignores its legacy checkout key` warning in `src/coga/validate.py`. Preserve all other validation, including `obsolete-key` for `scope: repo`, `launch_generation` and `period_generation`. Do not migrate or edit existing snapshots, delete tickets, change runtime behavior or filter Dream results.

Update the frozen snapshot section of the packaged `coga/workflows` topic to describe silent handling. Add regression coverage in `tests/test_validate.py` for a frozen step containing the legacy key. Verify that the key causes no warning and other step errors still surface.

Run the required Linux checks and compare `coga validate --json` before and after using the checkout implementation. The baseline at 7794d3576 had 48 such warnings across 9 tickets, two unrelated large-blackboard warnings and no errors. Confirm zero legacy checkout messages and no new errors. Record evidence and the PR here. The owner will advance the original ticket separately after merge and verification on main.

## Context

The installed CLI in the owner's checkout imports a separate source tree. Use `PYTHONPATH="$PWD/src" coga validate --json` from the repo root to test the branch.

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

branch: coga/stop-warning-on-frozen-checkout-keys
base: main
remote: origin

## Implement handoff

- Option A implemented in 6c09546b0: the `"checkout" in step` block is gone from
  `_check_step_shape` in `src/coga/validate.py`; `coga/workflows` ("Frozen
  snapshot, live content") now describes silent handling. The other
  `obsolete-key` checks, Dream's classifier and all snapshots are untouched.
- `test_frozen_step_legacy_checkout_key_is_silent` fails with the old
  `validate.py` and passes with the change. It also checks that a bad `requires:`
  on a step carrying the key is still an error.
- Validation before and after: 48 legacy checkout warnings on 9 tickets, now 0.
  The two `large-blackboard` warnings are unchanged; no errors either way.
- Rebase: `git/ticket-enter/run.py rebase` fetched, then Git refused because
  `validate-drift-obsolete-key-frozen-workflow-steps` has uncommitted owner
  edits. Live files were restored with `run.py restore`, and those edits were left alone.
  No rebase was needed: after the fetch `origin/main` equaled the merge base
  (0 behind). If main moves, a rebase will hit the same refusal until
  those edits are published.
- Remaining: peer review, PR, merge. After merge the owner verifies on main and
  advances the original ticket.

## PR

```yaml
title: Stop warning on frozen checkout keys
author: claude
author_evidence: >-
  Implement session ran in Claude Code (claude-opus-5-6); see Implement handoff.
head: 6c09546b078c33ccc71e6dd20455925df398b99f
base: 7794d3576b82c6580b54b60d388c769fd2b19d44
depth: skim
rationale: >-
  Small removal of one advisory warning, with a regression test and a full
  Linux run. Read the description for the accepted loss of visibility.
  Independent review is still pending at the implement step.
implementation: >-
  Validation no longer reports a legacy `checkout:` key on a frozen workflow
  step. The key was already ignored at runtime, and the warning invited people
  to rewrite snapshots that should stay intact. The workflows topic now
  describes the silent handling.
deviations: >-
  None. Other obsolete-key checks, runtime behavior, Dream and existing
  snapshots are unchanged.
limitations: >-
  Stale checkout keys on frozen steps are no longer visible in validation, as
  the owner accepted. Native Windows and macOS verification is deferred to
  release. The suite ran on Python 3.12.12, not the 3.11 floor.
files:
  src/coga/validate.py: >-
    Remove the legacy checkout key warning from the frozen step check.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: >-
    Document that the key is ignored and not reported.
  tests/test_validate.py: >-
    Cover a frozen step with the key: no warning, and other step errors still surface.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: >-
    Independent review belongs to the next workflow step, peer-review.
checks:
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: passed
    head: 6c09546b078c33ccc71e6dd20455925df398b99f
    base: 7794d3576b82c6580b54b60d388c769fd2b19d44
    detail: >-
      3363 passed, 27 skipped, 0 failed in 350.87s on Pop!_OS 24.04, Python 3.12.12.
  - command: PYTHONPATH="$PWD/src" coga validate --json
    status: passed
    head: 6c09546b078c33ccc71e6dd20455925df398b99f
    base: 7794d3576b82c6580b54b60d388c769fd2b19d44
    detail: >-
      Legacy checkout warnings went from 48 on 9 tickets to 0. The same two
      large-blackboard warnings remain and there are no errors. Run on the
      identical source tree just before commit.
```
