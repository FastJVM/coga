---
title: Idle-timeout kills an agent that is waiting on its own background job
status: active
owner: nicktoper
created: 2026-12-18 23:12
workflow: null
---

## Description

The REPL supervisor's idle-timeout (megalaunch default 900s, `repl_supervisor.py` around line 494) treats a REPL with no output as hung. An agent that has correctly started a multi-hour background job and is waiting for its completion notification is quiet by design. The watcher then SIGTERMs the whole process group (`os.killpg`, around line 431), which also kills the background job, and the run is reported as failed (exit 124). Expected: an agent that is waiting on a live background child it spawned is not idle, or at least the work it started is not killed with it.

### Observed (solarmonero, coga 0.4.1, 2026-12-18)

- `coga megalaunch` launched `randomx/49-…` (step implement). The agent froze the protocol, then started a chain of
  gem5 timing phases (baseline, shifts, grid, traced, about 3 h at 10 jobs) as a Claude Code background shell. It
  checked the first rows and said it would write the report when the chain finished.
- It then went quiet, as it should have. At 900 s the watcher stopped the REPL with `idle-timeout (no REPL activity
  for 900s)`, sent SIGTERM to the process group and reported exit 124. Megalaunch counted 49 as `failed`.
- The SIGTERM also killed the timing chain. Baseline (48 rows) and shifts (108) had finished. The 47-cell grid
  died partway (`build/pipeline-rx/logs/timing-grid.log` stops at `hw-core2-m16/S-sb/7`). The traced runs never started.
- The ticket stays `active` with a frozen protocol and a half-finished post-freeze campaign. The next session has
  to work out what ran.

### Done when

- An agent that is waiting on a live background job it started is not torn down by idle-timeout. For example,
  REPL descendants still running count as activity, or the backstop has a separate, longer limit while they run.
  max-session remains the hard cap.
- If the watcher does stop a session, the launch report and the ticket's events say whether background work was
  killed, so the next session doesn't have to work it out.
- Decide, and document in `coga/launch` or `coga/megalaunch`, whether tearing down a session also kills the
  detached work it started. Long campaigns need either to survive or to be told up front to detach
  (`setsid`/`nohup`) and record a pid.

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
