---
title: Unblock credits a person when an agent runs it
status: active
owner: nicktoper
created: 2026-12-22 11:48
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

`coga unblock` always records the answer as given by a person, even when an agent runs it. The log line and the resolved blocker both say `[human:<user>]`, so neither proves that a person answered. `coga block` credits the agent correctly.

### Steps to reproduce

Reproduced on 2026-12-22 in a throwaway repo, on the current `main` code for these commands.

1. Create a ticket on `code/with-review` and run `coga block --task probe --reason "need answer"`. The log says `[agent:claude] blocked: need answer`.
2. With an agent session's variables set (`COGA_SUPERVISED=1`, `COGA_EXPECTED_AGENT=claude`), run `coga unblock probe --answer "agent ran this"`.

Expected: the log and the blocker credit the agent. Actual:

`[probe] [human:alice] unblocked (blocked → active): agent ran this`

`resolved: [2026-12-22 11:47] [human:alice] agent ran this`

### Cause

`_apply_unblock` in `src/coga/resources/templates/coga/bootstrap/unblock/ticket.py` sets `actor = f"human:{cfg.current_user}"` without checking who is running it.

### Suggested fix

Credit the agent when `coga unblock` runs inside an agent session, and the person otherwise. Do not copy `coga block` as is: it credits whoever holds the current step, so a person answering at their own terminal on an agent step would be recorded as the agent.

### Done when

Tests cover an unblock from an agent session and one from a person's terminal, for both the log line and the resolved blocker.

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

pr: https://github.com/FastJVM/coga/pull/1406
branch: coga/bugs-unblock-credits-a-person-when-an-agent-runs
base: main
remote: origin
reviewed: d639f2c1aeab150fc448c62502322a325d3736b1

## Implement handoff

- Ticket's suggested fix alone could not work: `run_script_phase`
  (`src/coga/launch_script.py`) clears the supervision variables before the
  unblock script runs. The human approved passing the caller as an
  attribution-only `COGA_INVOKING_AGENT` (owned by `TASK_ENV_KEYS`, so it never
  survives by inheritance). Supervision variables are still cleared.
- Known limits: credit names who ran the command, not who decided. An agent
  relaying a chat answer, or a person using `!` inside a session, is credited as
  the agent. `coga ticket` authoring sessions set no supervision variables, so
  an unblock there still credits the human (out of scope).
- Full suite had one failure,
  `test_repl_supervisor.py::test_terminal_ticket_backstop_waits_for_a_live_pending_command`.
  It is a load-sensitive flake that predates this change: idle, 10/10 pass on
  both head and base; under CPU load, 2/10 fail on head and 1/10 on base.
  Not fixed here and no follow-up ticket filed.

## Peer review

- Codex rebased the single implementation commit onto `f6f68ac6a` with
  `git/ticket-enter`. The base added ticket state only. `git range-diff`
  confirmed the same patch at `d639f2c1a`. Pushed with a lease on `60de954ed`.
- Approved independently. The fresh Linux suite passed, including the earlier
  supervisor failure. See PR checks for the current and historical receipts.

## PR

```yaml
title: Credit the agent when it runs coga unblock
author: claude
author_evidence: "The implementation event records Claude Code (Claude Opus 5.6)."
head: d639f2c1aeab150fc448c62502322a325d3736b1
base: f6f68ac6a3aa4d8b2e048520ee7b0225d6fabb6b
depth: deep
rationale: >-
  The shared launcher now passes caller identity to stateless scripts.
  Independent review and the full Linux suite passed on the rebased head.
  The historical checks below include a supervisor timing failure also
  reproduced on the base.
implementation: >-
  The launcher passes the supervised session's agent to stateless command
  scripts as COGA_INVOKING_AGENT. coga unblock credits that agent in the log
  and the resolved blocker, and the configured human otherwise.
deviations: >-
  Adds a launcher variable the ticket did not mention, because the script child
  never receives the session's supervision variables. Approved by the human.
limitations: >-
  Attribution follows the session. Relayed answers and shell commands within
  a supervised agent session credit the agent. Unsupervised authoring sessions
  credit the configured human. Python 3.11 coverage was limited to unblock.
  Native Windows and macOS verification is deferred to release.
files:
  src/coga/launch_script.py: "Pass the invoking agent to stateless command scripts."
  src/coga/task_env.py: "Define COGA_INVOKING_AGENT and clear it at each launch."
  src/coga/resources/templates/coga/bootstrap/unblock/ticket.py: "Use the same caller for the event and the resolution."
  src/coga/resources/templates/coga/bootstrap/unblock/ticket.md: "Document who receives credit."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md: "Document the variable and its limits."
  tests/test_commands.py: "Exercise single and batch unblocks from agent sessions and terminals."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: d639f2c1aeab150fc448c62502322a325d3736b1
  base: f6f68ac6a3aa4d8b2e048520ee7b0225d6fabb6b
  detail: >-
    Codex reviewed all six files independently of Claude's implementation,
    with no session overlap or review edits to the implementation. Traced
    supervision through launch and megalaunch, script environment clearing,
    single and batch answers, validation and refusal paths. The same actor
    reaches both records using existing formats. Inherited markers are cleared
    and confer no authority. No unresolved findings.
checks:
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: passed
    head: d639f2c1aeab150fc448c62502322a325d3736b1
    base: f6f68ac6a3aa4d8b2e048520ee7b0225d6fabb6b
    detail: >-
      Pop!_OS 24.04 Linux, Python 3.12.12. 3282 passed, 27 skipped, 0 failed
      in 680.66s, including the previously flaky supervisor test.
  - command: 'TERM=dumb PYTHONPATH=$PWD/src "$TMPDIR/review311/bin/python" -m pytest -q tests/test_commands.py -k unblock'
    status: passed
    head: d639f2c1aeab150fc448c62502322a325d3736b1
    base: f6f68ac6a3aa4d8b2e048520ee7b0225d6fabb6b
    detail: "Pop!_OS 24.04 Linux, Python 3.11.15. 19 passed, 125 deselected, 0 skipped, 0 failed in 19.60s."
  - command: 'TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python "$TMPDIR/check_unblock_review.py"'
    status: passed
    head: d639f2c1aeab150fc448c62502322a325d3736b1
    base: f6f68ac6a3aa4d8b2e048520ee7b0225d6fabb6b
    detail: >-
      Pop!_OS 24.04 Linux, Python 3.12.12. 4 passed, 0 skipped, 0 failed in
      6.04s. Disposable CLI probe prompted on an active ticket with two open
      asks and one prior answer. Checked cross-ticket supervision, incomplete
      supervision and a clean terminal, retained history and repeat refusal
      without writes.
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json --task bugs/unblock-credits-a-person-when-an-agent-runs-it
    status: passed
    head: d639f2c1aeab150fc448c62502322a325d3736b1
    base: f6f68ac6a3aa4d8b2e048520ee7b0225d6fabb6b
    detail: "Pop!_OS 24.04 Linux, Python 3.12.12. 1 OK, no issues or fixes in 0.51s."
  - command: git diff --check origin/main..HEAD
    status: passed
    head: d639f2c1aeab150fc448c62502322a325d3736b1
    base: f6f68ac6a3aa4d8b2e048520ee7b0225d6fabb6b
    detail: "No whitespace errors in the reviewed diff."
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: failed
    head: 60de954ed594f6f89234b12c60dead5ecc775b8a
    base: a63ea9db7a5676062f156eb5e9fc462c4740ea26
    detail: >-
      1 failed, 3281 passed, 27 skipped in 473s on Pop!_OS 24.04, Python 3.12.12. The failure is the load-sensitive supervisor flake described in the handoff, reproduced on the base.
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q tests/test_repl_supervisor.py
    status: passed
    head: 60de954ed594f6f89234b12c60dead5ecc775b8a
    base: a63ea9db7a5676062f156eb5e9fc462c4740ea26
    detail: >-
      46 passed in 4.04s. Rerun of the file holding the flaky test; same machine and Python.
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q tests/test_commands.py -k unblock
    status: passed
    head: 60de954ed594f6f89234b12c60dead5ecc775b8a
    base: a63ea9db7a5676062f156eb5e9fc462c4740ea26
    detail: >-
      19 passed, 125 deselected in 10.56s. Same machine and Python.
  - command: coga validate --json --task bugs/unblock-credits-a-person-when-an-agent-runs-it
    status: passed
    head: 60de954ed594f6f89234b12c60dead5ecc775b8a
    base: a63ea9db7a5676062f156eb5e9fc462c4740ea26
    detail: >-
      1 ok, no issues.
```
