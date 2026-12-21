---
title: Idle-timeout kills an agent that is waiting on its own background job
status: active
owner: nicktoper
created: 2026-12-18 23:12
workflow: code/design-then-implement
---

## Description

The REPL supervisor's idle-timeout treats a REPL with no output as hung. An
agent that has started a long background job and is waiting for its completion
notification is quiet by design, so an unattended run tears it down mid-job,
the job dies with it, and the run is reported as failed (exit 124). Long
campaigns launched through `coga megalaunch` lose hours of work, and the next
session has to work out what ran.

Give a session with live background work a separate, longer idle limit, and
report any background work that was running when a liveness limit stops a
session.

Done means: a quiet agent with a live background job it started survives the
ordinary idle limit and is stopped only at the longer one (default 6 hours) or
at max-session. A quiet agent without such a job, including one whose only
descendants are helpers such as MCP servers, is still stopped at the ordinary
limit. After its job finishes, a quiet agent gets one full ordinary idle
interval before it is stopped. When the watcher stops a session on a liveness
limit, the launch report, the megalaunch and recurring results and the ticket's
`events.log` say which background work was running and whether it died or is
still alive (with its pid). The user docs state the teardown rule and a tested
way to detach work that must outlive the session. Tests cover each case.

### Decisions (owner, 2026-12-21)

- **Separate limit, not "a live child counts as activity".** max-session is
  unset by default, so counting children as activity would let a stuck child
  hold the queue forever. The longer limit applies even when max-session is
  unset. When max-session is set, it remains the hard cap.
- **Reach of the longer limit.** It applies wherever an ordinary idle limit is
  armed, measured from last REPL activity. Megalaunch and recurring resolve it
  as env > `[launch]` config > 6 hours. Attended `coga launch --idle-timeout`
  reads no `[launch]` limits today and uses the 6-hour constant. If the
  ordinary limit is larger, the ordinary limit wins. Zero or less disarms the
  longer limit: a session with a live job then waits until max-session.
- **Ending a session ends its background work.** Coga does not try to keep it
  alive. This also holds for a normal finish (`coga bump`, `mark done`,
  `block`), but only liveness stops need the report. Coga keeps its current
  signals and does not hunt down a job that survives them; it reports it.
- **Work that must outlive the session is explicitly detached by the agent**,
  with its pid recorded on the blackboard.
- **Fix it in the shared supervisor**, so it covers megalaunch, recurring and
  `coga launch --idle-timeout`. Native Windows has no idle-timeout, so only
  the reporting applies there (max-session teardown).

### Observed (solarmonero, coga 0.4.1, 2026-12-18)

- `coga megalaunch` launched `randomx/49-…` (step implement). The agent started
  a chain of gem5 timing phases (baseline, shifts, grid, traced; about 3 h) as
  a Claude Code background shell, checked the first rows, and said it would
  write the report when the chain finished.
- It then went quiet. At 900 s the watcher stopped the REPL with `idle-timeout
  (no REPL activity for 900s)`, sent SIGTERM to the process group and reported
  exit 124. Megalaunch counted 49 as `failed`.
- The timing chain died too: baseline (48 rows) and shifts (108) had finished,
  the 47-cell grid stopped partway, and the traced runs never started. The
  ticket stayed `active` with a half-finished campaign.

## Context

### Current code

- `src/coga/repl_supervisor.py::run_with_done_marker` owns the POSIX loop.
  `last_activity` moves only on PTY output or stdin. The idle and max-session
  checks both call the nested `_trigger_term`, which SIGTERMs the child's
  process group, then SIGKILLs it after `_KILL_GRACE_SECONDS`.
- `ReplOutcome.reason` carries the trigger text to callers. The timeout report
  is printed in `src/coga/launch.py` (the `termination_kind == "timeout"`
  branch) and megalaunch builds its own `failed` detail from
  `termination_reason` in
  `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py`.
  Recurring reports timeouts through `src/coga/recurring_runner.py`.
- Limits resolve in `src/coga/session_limits.py` as env > config > caller
  default. Megalaunch's default is `QUEUE_IDLE_TIMEOUT_SECONDS` (900 s) and
  `resolve_max_session` has no default. A new setting should follow the same
  pattern, including "zero or less disarms".
- `src/coga/repl_supervisor_nt.py` is the Windows supervisor. It uses a
  kill-on-close Job Object and ignores idle-timeout.
- Tests: `tests/test_repl_supervisor.py`, `tests/test_repl_supervisor_nt.py`,
  `tests/test_megalaunch.py`.

### Questions the design must settle

- **What actually kills the job.** Do not assume it is `killpg`. In a Claude
  Code session inspected on Linux on 2026-12-21, the Bash tool's shell ran in
  its own session and process group, outside the group the supervisor signals.
  The likely cause is Claude Code stopping its own shells on SIGTERM; this is
  untested. If so, a job could also be orphaned when the agent is SIGKILLed.
  Reproduce the teardown and check whether Codex behaves the same way, so
  the "was it killed" report is checked after exit, not assumed.
- **Telling a job from a helper.** Any live descendant is too broad: a local
  MCP server lives as long as the agent and would switch off the ordinary
  limit. Pick a simple rule that works for Claude Code and Codex, and state
  what it misclassifies. A job already detached and reparented is not a
  descendant; decide whether it is simply out of scope.
- **Finding descendants on Linux and macOS.** macOS has no `/proc`, and
  `psutil` is not a dependency. Keep polling cheap: the check matters only
  once the ordinary idle limit has expired.
- **A detach recipe that works**, tested for Linux and macOS. `nohup` alone is
  not enough: it ignores SIGHUP but neither leaves the process group nor blocks
  SIGTERM. Stock macOS has no `setsid` command. On Windows the supervisor's
  kill-on-close Job ends everything on every exit, so document that there is
  no way to detach there.
- **Carrying the report.** `logfile.append_log` can write it, but nothing
  writes the timeout reason to `events.log` today. `launch.LaunchResult` has
  only `kind` and `exit_code`, and `recurring_runner._unfinished_reason` writes
  its own text, so recurring loses the detail. A delegated recurring run
  launches a bootstrap target; its line must reach the period ticket.
- **Windows reporting.** If it needs its own process enumeration, propose a
  sibling ticket instead of growing this one.

### Related work

- `overnight/2-make-megalaunch-loop-until-no-approved-work-is-l` edits the same
  megalaunch code and estimates about 45 minutes for three consecutive idle
  failures. A stuck job can now hold the queue for 6 hours, so whichever
  ticket lands second must correct that estimate.
- `coga-dev/testing` (`docs/contexts/coga-dev/testing/SKILL.md`, "Verification
  tiers and receipts") is cited, not attached: per-change checks run on Linux;
  macOS and Windows are checked at release.

### Docs to update in the same PR

These topics are cited, not attached, because this ticket edits them. Paths are
under `src/coga/resources/templates/coga/bootstrap/contexts/coga/` unless given
in full.

- `coga/launch` (`launch/SKILL.md`, "Options and exits"): owns the
  `--idle-timeout` / `--max-session` contract, so the teardown rule and the
  detach guidance belong here.
- `coga/megalaunch` (`megalaunch/SKILL.md`, "Sessions"): link to that rule.
- `coga/configuration` (`configuration/SKILL.md`, the `[launch]` row), plus the
  packaged `coga.toml` template, if a config key is added.
- `coga-dev/internals/agent-spawn`
  (`docs/contexts/coga-dev/internals/agent-spawn/SKILL.md`): the passages on
  outcome kinds and `reason`, and on native Windows idle-timeout.
- An agent must learn the detach rule before it starts a long job. Decide
  whether a composed prompt layer needs one line, since it may never read
  `coga/launch`. Candidates: `prompt-megalaunch.md` and `prompt-queue.md` under
  `src/coga/resources/`.

### Out of scope

- Keeping background work alive across teardown, or resuming it.
- Adding idle detection on Windows, or a default max-session.
- Repairing the solarmonero campaign.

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
