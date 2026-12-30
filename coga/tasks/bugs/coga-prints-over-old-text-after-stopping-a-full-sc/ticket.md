---
title: Coga prints over old text after stopping a full-screen agent
status: active
owner: nicktoper
created: 2026-12-26 14:37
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

After Coga stops an agent that uses the terminal's alternate screen, Coga's own last lines are printed over the agent's exit banner, so the end of a launch is hard to read. The terminal stays usable.

## Context

Found in the [OpenCode bug hunt, B3](../../v1/09-make-adding-a-third-agent-one-registry-edit/bugs.md#b3-coga-prints-over-the-agents-exit-banner)
on 2026-12-26 with OpenCode 1.18.9 on Linux.

### Reproduction

1. Launch any ticket with OpenCode and let it run `coga bump`.
2. Read the last lines in the terminal.

Expected: OpenCode's exit banner, then Coga's lines, each on its own line.
Actual: Coga's lines start higher up and overwrite the banner, for example
`Launch: agent exited with code 0 containing hello`.

Likely cause: OpenCode handles SIGTERM, leaves the alternate screen itself and
prints a banner. `repl_supervisor._TTY_SANITIZE` then sends `ESC[?1049l` again,
which restores the cursor position saved when the agent started. The
sequence is still needed for an agent that dies without its own cleanup.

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

pr: https://github.com/FastJVM/coga/pull/1423
branch: coga/bugs-coga-prints-over-old-text-after-stopping-a-
base: main
remote: origin
reviewed: a158cf7822250294d12c89e2f31ed2fe8debb4bd

## Findings (implement)

Cursor positions measured by DSR on Linux, agent left cleanly vs. died in the
alternate screen:

- Original `?1049l`: cursor wrong after a clean leave in tmux 3.4, right in
  kitty 0.32.2 and alacritty 0.13.2, so the bug depends on the terminal.
- `ESC 7` then `?1049l`: still wrong in tmux. Ruled out.
- `?1049h?1049l` (enter, then leave): right in all three, in both cases.

The owner approved the pair initially. Tracking 1049h/l in the POSIX output
loop would need a split-sequence parser and cannot cover Windows, where
Coga never sees the agent's output.

## Peer review

Codex rebased the implementation to `190c7257e` over a ticket-only update
on main. The pair fixed the clean exit in tmux and Vim but saved the wrong
cursor in Vim 9.1 when the agent died in the alternate screen. With the
main cursor at 12,1 and alternate at 4,15, the pair restored 4,15 in Vim
and 12,1 in tmux. Coga overwrote prior shell output in Vim.

Owner approved using a bare leave on POSIX signal deaths and the pair
for normal exits after a stop. That avoids parsing but exit status only
approximates whether the agent restored the screen. Windows keeps the pair.
Codex committed and pushed the correction as `a158cf782`. The tmux and Vim
checks passed for handled stops, SIGTERM deaths and SIGKILL escalation.

## PR

```yaml
title: Keep the agent's exit banner readable after Coga stops it
author: claude
author_evidence: >-
  Claude Code (Opus 5.6) implemented the enter/leave pair. Codex added the
  POSIX signal-death correction during peer review.
head: a158cf7822250294d12c89e2f31ed2fe8debb4bd
base: 35c768263fe5e4f88b68169eb85c1b034354b7e1
depth: skim
rationale: >-
  The full Linux suite passed. Tests in tmux and Vim reproduced both
  overwrites and verified the fix. Check the exit-status assumption and
  Windows behavior below.
implementation: >-
  After a Coga stop, a second bare leave can move the cursor back over the
  agent's exit banner. Coga enters the alternate screen before leaving it
  to save the current cursor. If a signal kills the POSIX child, Coga
  retains the original bare leave so Vim's terminal preserves the shell
  cursor. Windows uses the pair. Natural exits receive no reset.
deviations: >-
  The owner approved distinguishing POSIX signal deaths after review
  reproduced an overwrite in Vim with the unconditional pair.
limitations: >-
  Exit status cannot prove whether the agent restored the screen. The
  pair may cause a brief flash. Review used stand-ins in tmux 3.4 and
  Vim 9.1. Real OpenCode, xterm, iTerm2, Terminal.app and Windows Terminal
  were untested. Python 3.11 coverage was limited to supervisor tests.
  Native Windows and macOS verification is deferred to release.
files:
  src/coga/repl_supervisor.py: >-
    Select the alternate-screen reset from the POSIX wait status and
    provide the enter/leave pair to Windows.
  tests/test_repl_supervisor.py: >-
    Check the actual reset after a handled stop, a signal death and a
    natural exit, plus the order of the shared escape sequences.
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: >-
    Explain both reset paths and the limits of the POSIX status check.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: a158cf7822250294d12c89e2f31ed2fe8debb4bd
  base: 35c768263fe5e4f88b68169eb85c1b034354b7e1
  detail: >-
    Codex independently reviewed Claude's implementation and self-reviewed
    its own correction in a158cf782. Re-read the full rebased diff and
    traced launch through both supervisors, including natural exits, non-TTY
    runs, timeouts and failed waits. No data formats changed. Terminal
    comparisons confirmed the Vim finding is resolved. No open findings.
checks:
  - command: >-
      env -u COGA_DONE_SENTINEL -u COGA_IMPORTANT_WEBHOOK_URL TERM=dumb
      PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: passed
    head: a158cf7822250294d12c89e2f31ed2fe8debb4bd
    base: 35c768263fe5e4f88b68169eb85c1b034354b7e1
    detail: >-
      3409 passed, 27 skipped, 0 failed in 303.25s on Pop!_OS 24.04 LTS,
      Python 3.12.12.
  - command: >-
      env -u COGA_DONE_SENTINEL -u COGA_IMPORTANT_WEBHOOK_URL TERM=dumb
      PYTHONPATH=$PWD/src "$TMPDIR/review311/bin/python" -m pytest -q
      tests/test_repl_supervisor.py tests/test_repl_supervisor_nt.py
    status: passed
    head: a158cf7822250294d12c89e2f31ed2fe8debb4bd
    base: 35c768263fe5e4f88b68169eb85c1b034354b7e1
    detail: >-
      115 passed, 18 skipped, 0 failed in 11.37s on Pop!_OS 24.04 LTS,
      Python 3.11.15 in a disposable test environment.
  - command: >-
      env -u COGA_DONE_SENTINEL -u COGA_IMPORTANT_WEBHOOK_URL
      PYTHONPATH=$PWD/src .venv/bin/python "$TMPDIR/review-tmux.py"
    status: passed
    head: a158cf7822250294d12c89e2f31ed2fe8debb4bd
    base: 35c768263fe5e4f88b68169eb85c1b034354b7e1
    detail: >-
      Five comparisons passed in 5.26s on Pop!_OS 24.04 LTS, Python 3.12.12,
      tmux 3.4. A disposable agent under run_with_done_marker left the
      alternate screen on SIGTERM and printed two lines. The old reset lost
      the second line. Both survived with the fix. SIGTERM and SIGKILL deaths,
      plain output and natural exits remained readable.
  - command: >-
      env -u COGA_DONE_SENTINEL -u COGA_IMPORTANT_WEBHOOK_URL
      COGA_SYSTEM_TMPDIR="$TMPDIR" PYTHONPATH=$PWD/src
      vim -Nu NONE -i NONE -n -es -S "$TMPDIR/review-final.vim"
    status: passed
    head: a158cf7822250294d12c89e2f31ed2fe8debb4bd
    base: 35c768263fe5e4f88b68169eb85c1b034354b7e1
    detail: >-
      Three comparisons passed in 6.94s on Pop!_OS 24.04 LTS, Python 3.12.12,
      Vim 9.1. A disposable terminal ran the supervisor after 20 shell lines.
      The bare leave lost a banner line and the unconditional pair overwrote
      shell lines on signal deaths. The fix preserved both banner lines after
      a handled stop and shell output after SIGTERM and SIGKILL.
  - command: >-
      env -u COGA_DONE_SENTINEL -u COGA_IMPORTANT_WEBHOOK_URL
      COGA_SYSTEM_TMPDIR="$TMPDIR" PYTHONPATH=$PWD/src
      .venv/bin/python "$TMPDIR/review-timeout.py"
    status: passed
    head: a158cf7822250294d12c89e2f31ed2fe8debb4bd
    base: 35c768263fe5e4f88b68169eb85c1b034354b7e1
    detail: >-
      Three PTY cases passed in 1.52s on Pop!_OS 24.04 LTS, Python 3.12.12.
      Timeouts reported 124 after either a handled stop or a signal death.
      An injected wait error propagated after the original reset. Checked
      both payloads byte for byte against the base and expected change.
```
