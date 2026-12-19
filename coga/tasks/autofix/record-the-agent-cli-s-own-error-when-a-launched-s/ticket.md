---
title: Record the agent CLI's own error when a launched session fails
status: active
owner: nicktoper
created: 2026-12-18 10:12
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
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
step: 4 (review)
---

## Description

Interactive `coga launch` sessions with the codex CLI sometimes die about 1 s after spawn. The record then says only `usage_reason: "codex rollout not found for cwd: <path>"`, a symptom of no session having been written. The CLI's own error, and any exception in Coga's supervisor, is lost. Reported from manycore-com/magicator2 (`autofix/surface-why-codex-launches-die-within-a-second-of`): four cases between 2026-12-08 and 2026-12-11, all `agent=codex`, all fixed by a manual relaunch.

Two failure shapes, two gaps in `src/coga/`:

1. **The child exits non-zero on its own** (3 cases: `exit_code: 1`, `exit_kind: natural`, 0.75–1.15 s). `repl_supervisor.run_with_done_marker` copies PTY output straight to the terminal and keeps none of it. A TUI that uses the alternate screen may clear its error on exit, and nothing reaches `events.log` or the session log.
2. **The supervisor itself raises** (1 case, 2026-12-11 15:21 on step `frame-options`, right after a session that ended with exit 130: `exit_code: null`, `exit_kind: null`, `outcome_status: failed`). `launch.py` maps any `BaseException` to `failed` and records neither its type nor its message. One candidate: the unguarded `os.write(master_fd, data)` in the stdin branch, which raises `OSError` (EIO) when keystrokes arrive after the child has died. Every other PTY read and write there is guarded.

Codex's own logs (`~/.codex/logs_2.sqlite`, the daemon logs) keep only a few days and no longer cover these cases, so the root cause cannot be shown now. The fix is to make the next occurrence explain itself.

Done when:

- The supervisor keeps a bounded tail of the child's PTY output (about 4 KiB, ANSI sequences stripped, configured secret values redacted the way usage capture already redacts them).
- When a session is not `completed` (a non-zero natural exit, a crash, or an exception in the supervisor), the usage record in `events.log` and the session log carry that tail and the exception's type and message (for example a `failure_output` field and a `failure_exception` field), and `coga launch` prints them after the REPL exits.
- The `os.write(master_fd, …)` in the stdin branch no longer escapes the loop when the child has gone; the loop ends through the normal EOF and waitpid path.
- Tests cover a child that prints an error and exits 1 within a second, a supervisor exception, and a write to the master after the child exits. The docs that describe the usage record schema are updated.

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

pr: https://github.com/FastJVM/coga/pull/1377
branch: coga/autofix-record-the-agent-cli-s-own-error-when-a-
base: main
remote: origin
reviewed: 9310a628e4a3df15239c3e1e0e822a4592c3b53a

## Decisions

- Owner approved (attended session, 2026-12-18): `failure_output` redacts configured secret values only and keeps local paths (they are the diagnostic); it is dropped when `_configured_secret_values` is None. `failure_exception` is always kept, secret-redacted.
- `OutputTail` is caller-owned (passed as `output_tail=` into `run_with_done_marker`) so the tail survives a supervisor exception. Native Windows and the non-TTY fallback capture no output; their records carry only `failure_exception`.
- `KeyboardInterrupt` stays `interrupted` with no `failure_exception`; the output tail is still recorded.
- Fields added without a schema bump, like `exit_kind`.

## Peer review

Owner approved the three corrections and a merge to preserve the published
tip. Rebased onto `90559fd56` with ticket-enter and merged `0e137f61a`
without tree changes. Fixed redaction at both cutoffs, restricted ignored
input errors to EIO and retained missing-file diagnostics from the supervisor.
The separate prompt discussion lives in `clarify-when-peer-reviewers-can-fix-findings`.

## PR

```yaml
title: Record the agent CLI's own error when a launched session fails
author: claude
author_evidence: >-
  Claude Code (claude-opus-5-5) implemented the change. Codex made review
  corrections in 6dfabcec3 and 9310a628e during a separate attended session.
head: 9310a628e4a3df15239c3e1e0e822a4592c3b53a
base: 90559fd564d69027381d2ba48993835b435f61cc
depth: skim
rationale: >-
  Check the disclosure tradeoff for Git-tracked logs. Local paths remain visible
  and the tail can include any terminal text, including input echoed by the CLI.
  The Linux suite and targeted PTY, redaction and schema checks cover the change.
implementation: >-
  An interactive POSIX launch retains the last 16 KiB of raw PTY output.
  On incomplete sessions Coga strips terminal escapes, redacts configured
  ticket secrets and keeps up to 4096 characters. A conservative cut at the
  start of a rolled buffer can discard extra text to avoid exposing a partial
  secret. Coga prints the diagnostics to stderr and adds optional fields to
  schema 2. Supervisor errors include the exception type and message.
  Late input that encounters EIO now finishes through EOF and waitpid.
  Other write errors propagate. Missing agent CLIs retain their startup handling.
deviations: >-
  One usage record follows the existing routing to ticket events.log or
  the session log for refs without a ticket directory.
limitations: >-
  Native Windows and inherited non-TTY stdio provide no output tail.
  If configured values are unavailable, capture omits output and retains the
  exception text without secret substitution. KeyboardInterrupt retains the
  interrupted classification. The original Codex failures remain unexplained.
  Tests use synthetic children, including POSIX-only PTY cases. Native Windows
  and macOS checks are deferred to release.
files:
  src/coga/repl_supervisor.py: "Collect PTY output and ignore only EIO when forwarding input."
  src/coga/launch.py: "Keep diagnostics across supervisor failures and distinguish a missing CLI."
  src/coga/usage.py: "Redact, bound, print, persist and read the optional failure fields."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Describe the PTY buffer and input handling."
  docs/contexts/coga-dev/internals/activity-capture/SKILL.md: "Specify failure fields, capture gates and redaction limits."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md: "Explain how to find startup errors and what the log retains."
  tests/test_repl_supervisor.py: "Exercise a fast alternate-screen exit, tail handling, EIO and unexpected write errors."
  tests/test_launch.py: "Check exception capture, buffer rollover and the missing-CLI exemption."
  tests/test_usage.py: "Verify old records, both log destinations, output bounds and redaction."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 9310a628e4a3df15239c3e1e0e822a4592c3b53a
  base: 90559fd564d69027381d2ba48993835b435f61cc
  detail: >-
    Codex independently reviewed Claude's nine-file diff, traced the shared spawn
    and capture paths and reviewed the resulting head. Codex authored and
    self-reviewed the corrections to boundary redaction, stdin error handling and
    FileNotFoundError capture. No unresolved findings. An additional synthetic
    check covered 49 UTF-8 byte and character cutoffs with overlapping values.
checks:
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: passed
    head: 9310a628e4a3df15239c3e1e0e822a4592c3b53a
    base: 90559fd564d69027381d2ba48993835b435f61cc
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.12.12. 3200 passed, 27 skipped, 0 failed in 258.24s.
  - command: >-
      PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q tests/test_repl_supervisor.py tests/test_launch.py tests/test_usage.py -k 'output_tail or stdin_write or failure_output or failure_fields or spawn_captures or schema_two_record_without_exit_fields or missing_agent_cli'
    status: passed
    head: 9310a628e4a3df15239c3e1e0e822a4592c3b53a
    base: 90559fd564d69027381d2ba48993835b435f61cc
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.12.12. 31 passed, 252 deselected, 0 skipped, 0 failed in 0.67s.
  - command: PYTHONPATH=$PWD/src .venv/bin/python "$TMPDIR/peer_pty.py"
    status: passed
    head: 9310a628e4a3df15239c3e1e0e822a4592c3b53a
    base: 90559fd564d69027381d2ba48993835b435f61cc
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.12.12. Two disposable integration checks
      passed, zero skipped or failed. A shell child on the real POSIX supervisor
      cleared the alternate screen and exited 1 in 0.006s per run. Verified stderr,
      redacted synthetic token, preserved path, record readback and correct
      destination for a task and a bootstrap ref.
  - command: PYTHONPATH=$PWD/src .venv/bin/coga validate --task "$COGA_TASK_SLUG" --json
    status: passed
    head: 9310a628e4a3df15239c3e1e0e822a4592c3b53a
    base: 90559fd564d69027381d2ba48993835b435f61cc
    detail: "One ticket validated with no issues."
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 9310a628e4a3df15239c3e1e0e822a4592c3b53a
    base: 90559fd564d69027381d2ba48993835b435f61cc
    detail: "No whitespace errors."
  - command: native Windows and macOS full suite
    status: not-run
    detail: "Deferred to release per coga-dev/testing. This run provides no Python 3.11 floor evidence."
```
