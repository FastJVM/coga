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
step: 2 (peer-review)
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

branch: coga/bugs-coga-prints-over-old-text-after-stopping-a-
base: main
remote: origin

## Findings (implement)

Cursor positions measured by DSR on Linux, agent left cleanly vs. died in the
alternate screen:

- Current `?1049l`: cursor wrong after a clean leave in tmux 3.4; right in
  kitty 0.32.2 and alacritty 0.13.2, so the bug depends on the terminal.
- `ESC 7` then `?1049l`: still wrong in tmux. Ruled out.
- `?1049h?1049l` (enter, then leave): right in all three, in both cases.

Decision: the human approved the enter/leave pair in `_TTY_SANITIZE`.
Rejected: tracking 1049h/l in the POSIX output loop; it needs a split-sequence
parser and cannot cover Windows, where Coga never sees the agent's output.

Implemented in `adf1b7bb2`. Nothing remains for this step. Real OpenCode was
not run; a stand-in agent under the real supervisor in tmux reproduced the bug
with the old sequence and showed it fixed with the new one.

## PR

```yaml
title: Keep the agent's exit banner readable after Coga stops it
author: claude
author_evidence: >-
  Implement session ran in Claude Code (Claude Opus 5.6).
head: adf1b7bb219967fc847606f4f27b9a1e49aa3080
base: ad96108171f337d1809f24a116fa53261493eb62
depth: skim
rationale: >-
  One escape sequence added to an existing reset, understood and measured in
  three terminals. Read the limitations for the terminals not tested.
implementation: >-
  _TTY_SANITIZE now enters the alternate screen before leaving it. A bare
  second leave made tmux restore the cursor saved at agent start, so Coga's
  lines overwrote the banner. The POSIX and Windows supervisors share it.
deviations: >-
  None.
limitations: >-
  Tested in tmux 3.4, kitty 0.32.2 and alacritty 0.13.2 with stand-in agents,
  not real OpenCode. xterm, iTerm2, Terminal.app and Windows Terminal are
  untested. The screen may flash briefly on a stop. Python 3.11 was not run.
  Native Windows and macOS verification is deferred to release.
files:
  src/coga/repl_supervisor.py: >-
    Enter the alternate screen before leaving it, with the reason.
  tests/test_repl_supervisor.py: >-
    Guard the enter/leave order.
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: >-
    Document the behavior for both platforms.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: >-
    Independent review belongs to a later step.
checks:
  - command: >-
      env -u COGA_DONE_SENTINEL -u COGA_IMPORTANT_WEBHOOK_URL TERM=dumb
      PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: passed
    head: adf1b7bb219967fc847606f4f27b9a1e49aa3080
    base: ad96108171f337d1809f24a116fa53261493eb62
    detail: >-
      3408 passed, 27 skipped in 276.23s; Pop!_OS 24.04 LTS, Python 3.12.12.
  - command: >-
      run_with_done_marker in tmux 3.4 with a disposable stand-in agent,
      old and new sequences
    status: passed
    head: adf1b7bb219967fc847606f4f27b9a1e49aa3080
    base: ad96108171f337d1809f24a116fa53261493eb62
    detail: >-
      Clean leave: the old sequence lost the second banner line, the new one
      kept both. Death in the alternate screen: same correct output for both.
```
