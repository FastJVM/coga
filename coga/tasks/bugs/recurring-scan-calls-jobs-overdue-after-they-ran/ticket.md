---
title: Recurring scan calls jobs overdue after they ran
status: active
owner: nicktoper
created: 2026-12-23 12:12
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
step: 4 (review)
---

## Description

The scan table printed by `coga recurring` says `overdue Nd` for jobs that already ran for their current period. Weekly and monthly jobs look late most of the time when nothing is.

### Steps to reproduce

Seen on 2026-12-23 (a Wednesday), in a repo where every enabled job had already run for its current period.

1. Service a weekly job (`0 9 * * 1`) on Monday.
2. Run `coga recurring` on Wednesday.

Actual:

    dream                overdue 2d (Mon 09:00)     skip (ran this period)
    patents-watch        overdue 22d (Tue 09:00)    skip (ran this period)

`dream` had run on Monday at 12:44 and `patents-watch` on Dec 21.

Expected: a serviced job is not called overdue or ready.

### Cause

`_firing_label` in `src/coga/recurring_runner.py` receives only the last scheduled firing and the current time. It prints `ready` under 24 hours and `overdue Nd` after that, without knowing whether the period was serviced. `scan_rows` calls it for every row.

### Suggested fix

Use `ready` and `overdue Nd` only for a job that is due. For a serviced job (`task.ref is None` in `scan_rows`), show the firing neutrally, for example `last due Mon 09:00`. A date would read better than a weekday for monthly jobs. The label for open runs, inactivity skips and agent refusals needs a choice too.

This changes display only: which jobs launch, and in what order, stays the same.

### Done when

Tests on `scan_rows` cover the time label for a serviced weekly or monthly job, a due job under 24 hours old, and a due job over 24 hours old.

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

pr: https://github.com/FastJVM/coga/pull/1412
branch: coga/bugs-recurring-scan-calls-jobs-overdue-after-the
base: main
remote: origin
reviewed: 97e9a401202d15c1369fd0dc9fa74158c346b06f

## Implement handoff

- Owner approved the labels in session: `ready` / `overdue Nd` only for jobs
  found due (launching, or refused for want of an agent). Serviced, open-run
  and inactivity rows read `last due Mon Dec 21 09:00`.
- Accepted tradeoff: a long-stuck open run no longer shows its age in days,
  because the scan does not know whether that run covers this period.
- Claude Code (Opus 5.6) verified 3af20dca0416ce685a77a3f53d3a7cd10226f56b
  against 2a16f85053b78c5e1b894cc4be18f17b3d4dc9da on Pop!_OS 24.04 with
  Python 3.12.12. With COGA_* unset, `PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m pytest -q`
  reported 3358 passed, 27 skipped, 0 failed in 445.77s.

## Peer review

Codex rebased onto the ticket state commit on main. Git range-diff confirmed
the same patch, pushed with a lease as 97e9a4012. Independent review passed
without corrections. Native Windows and macOS checks are deferred to release.

## PR

```yaml
title: Call only due recurring jobs ready or overdue in the scan table
author: claude
author_evidence: >-
  The implementation session log identifies Claude Code (Claude Opus 5.6).
head: 97e9a401202d15c1369fd0dc9fa74158c346b06f
base: b4806a91ca485e39bd0e84db7e03eac269d3c594
depth: merge
rationale: >-
  The change only formats the time column using the existing scan decisions.
  Independent review and the full Linux suite passed. Scheduling, launch
  order and persisted state are unchanged.
implementation: >-
  scan_rows uses the ready/overdue label only for launchable jobs and agent
  refusals. Serviced periods, open runs and inactivity skips use a new neutral
  label with the firing's date, such as "last due Mon Dec 21 09:00".
deviations: >-
  None. The owner chose the open-run, inactivity and refusal labels the ticket
  left open.
limitations: >-
  An open run no longer shows days since the last firing because the scan
  cannot tell which period that run covers. Native Windows and macOS checks
  are deferred to release.
files:
  src/coga/recurring_runner.py: >-
    Add the neutral label and choose the label by whether the job is due.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: >-
    Document what the scan table's time column means.
  tests/test_recurring.py: >-
    Check launch, refusal, serviced, open and inactive rows for weekly,
    monthly and recent firings, including inactivity without a firing.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 97e9a401202d15c1369fd0dc9fa74158c346b06f
  base: b4806a91ca485e39bd0e84db7e03eac269d3c594
  detail: >-
    Codex (GPT-6) reviewed the full rebased diff independently, with no
    overlap with Claude's implementation session. Traced scan_due through
    the console table and launch queue, including force, skips, refusals and
    errors. A frozen-clock CLI check in a temporary repo showed both serviced
    jobs with the correct December dates and no launches. Refusal rows
    switched from ready to overdue 1d at 24 hours. No findings.
checks:
  - command: |-
      unset ${!COGA_@}
      export UV_CACHE_DIR="$TMPDIR/uv-cache" PIP_CACHE_DIR="$TMPDIR/pip-cache"
      uv venv --python "$(command -v python3.11)" "$TMPDIR/review311" && uv pip install --python "$TMPDIR/review311/bin/python" -r pyproject.toml --extra test && PYTHONPATH=$PWD/src TERM=dumb "$TMPDIR/review311/bin/python" -m pytest -q
    status: passed
    head: 97e9a401202d15c1369fd0dc9fa74158c346b06f
    base: b4806a91ca485e39bd0e84db7e03eac269d3c594
    detail: >-
      3358 passed, 27 skipped, 0 failed in 518.90s on Pop!_OS 24.04 LTS
      (Linux), Python 3.11.15.
```
