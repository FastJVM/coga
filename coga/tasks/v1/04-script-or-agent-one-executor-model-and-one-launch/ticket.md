---
title: 'Script or agent: one executor model and one launch loop'
status: active
owner: nicktoper
created: 2026-11-20 17:10
contexts:
- coga-dev/principles
- coga/launch
- coga/script-tickets
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
    checkout: control
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
    checkout: control
  - name: review-design
    assignee: owner
    checkout: control
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
    requires: branch
    checkout: create-or-reuse
  - name: peer-review
    contexts:
    - coga/steps/code/peer-review
    assignee: other-agent
    checkout: reuse-required
  - name: open-pr
    assignee: agent
    requires: pr
    checkout: control
  - name: review
    assignee: owner
    checkout: reuse-required
step: 7 (review)
agent: claude
---

## Description

Coga is hackable by design, so the code a person must read to change how it
runs work has to stay small. Today the rule for "what happens after a step
ends" is written three times, in `launch.py`, `launch_script.py` and
megalaunch's `ticket.py`, and the copies disagree. Replace them with one loop
that ordinary launch, recurring and megalaunch all call. A step is a script, an
agent, or a human handoff. Done means the rule exists once, and someone can
read or change it in one place.

This builds on the runner and environment helpers from
`v1/one-child-environment-and-one-script-runner`, merged as #1418.

### Settled by the owner

- A ticket is a script, an agent, or text. It is deterministic by default, and
  an agent is called only for judgment. (2026-11-19)
- A script that leaves its step open hands the same step to the agent. A script
  failure is not escalated inside the ticket. (2026-11-19)
- `coga exit` is dropped. Sessions keep ending through today's done signal,
  and `bump`, `mark` and `block` keep sending it. (2026-12-25)
- This ships before 1.0, because a small surface is part of the product.
  (2026-12-25)

### The rule

For each step, in this order:

1. **Check.** Stop on the first of: a recorded exit failure, a terminal status,
   a human handoff, a step nobody can run, a blocked script step, the step
   limit, a spent time budget. If an agent runs next, then check, in this
   order: the caller's `agent_refusal`, the terminal, the agent's CLI. Nothing
   has been written yet.
2. **Enter.** Run the workflow's `enter` script. If one ran, re-read the config
   and ticket and repeat the check, because `enter` can switch branches.
3. **Preflight, then write.** For a script, resolve its secrets. For an agent,
   run the full `prepare_agent_launch` (prompt, secrets, command size). Only
   then write the launch preparation, if there is one.
4. **Script.** Run the step's script if it has one, at most once per step per
   launch, then decide.
5. **Agent.** If the script left the step open, or there was none, run one agent
   session, then decide. After a script, first repeat the agent checks and
   preflight; a refusal here says that the script's work was kept.

**Decide.** Re-read the ticket and take the first match:

1. The agent process could not start: `exec-failed`.
2. An exit failure is recorded: `exit-failed`.
3. The ticket is gone: `gone`.
4. The status is `blocked`: `blocked`. If the session timed out, this applies
   only when it recorded a new ask.
5. The session timed out: `timeout`.
6. The exit code is nonzero: `script-failed` or `crashed`.
7. The status is no longer `active`: `done` or `canceled`.
8. The step changed: start again at 1 with the new step.
9. Nothing changed: after a script, go on to the agent. After an agent, stop
   with `unchanged`.

The reason never hides a failed process. `exit_code` keeps the child's nonzero
code whatever the reason is, and is 1 for an exit failure after a clean child.
The done signal already turns a normal finish into exit 0.

A human handoff has one exception. With `allow_assist` and `--agent`, an agent
may run the first step of a launch even if a human owns it. Ordinary launch
allows this. Megalaunch and recurring do not.

A bootstrap target has no steps: run its script if it has one, otherwise one
agent session, then stop. An agent that exits cleanly without its done signal
ends with `ended`.

### Acceptance criteria

The loop
- [x] `launch.run_ticket(cfg, ref, options, tmp_scope) -> LaunchResult` is the only code
  that moves from one step to the next. `run_script_chain`, `ScriptChainResult`,
  `_classify_script_handoff`, `_LaunchInvocation`, `_launch`,
  `_harness_stop_reason` and `_require_agent_after_script` are gone from
  `src/coga`. `_launch_chain` and `_chain_stop_result` are gone from
  megalaunch's `ticket.py`.
- [x] Tests run every outcome in the rule through `run_ticket`, and these
  overlaps: an `exit` script fails after the step advanced; a script marks the
  ticket done but its `exit` script fails; an agent exits nonzero after
  advancing; a session blocks at wrap-up and then times out; the ticket is
  deleted and the agent exits nonzero; `enter` changes the config; the agent's
  CLI is missing after a script did its work.
- [x] Before an executor starts, a missing secret, oversized command or other
  refusal leaves no launch preparation or launch audit. The workflow's own
  `enter` writes remain. See the delegated-period exception below.
- [x] Megalaunch with `--agent` never runs an agent on a step a human owns,
  including the first step of a ticket that has not been prepared yet.
- [x] A headless script handoff returns agent-refused with exit 0 and the
  caller’s refusal. The sweep still exits 2 on blocked or skipped work.
- [x] One function writes a launch preparation, used by launch, megalaunch and
  delegated periods. Megalaunch's `_write_preparation` and the write inside
  `recurring_runner.start_period` are gone.

Callers
- [x] The options hold plain data and no callbacks: `args`, `agent_override`,
  `allow_assist`, `launch_context`, `actor`, `max_steps`, `limits`,
  `agent_refusal`, `failure_important` and `handle_signals`. `prompt_report`,
  `return_timeout`, `require_agent_target`, `record_launch`,
  `recurring_authorized`, `format_bridge` and `before_final_spawn` no longer
  exist as launch parameters.
- [x] `--prompt-report` and `--read-only` are their own functions and never
  enter the loop. A prompt report still runs no ticket code and creates no
  scratch directory. Read-only dispatch keeps its documented contract.
- [x] The recurring-owner check, the format bridge and the agent-only check for
  a delegate are made by the callers that need them, before `run_ticket`.
- [x] A delegated period calls `run_ticket` once. `launch_with_before_spawn` is
  gone. The period still completes only when the delegate sends its done
  signal, never on a clean exit or a kill.
- [x] Megalaunch keeps selection, ordering, owner scope, budgets, the return to
  the start branch and session publication. It calls `run_ticket` once per
  ticket and turns the result into its summary row. A ticket left unchanged by
  its agent is still `failed`, so a run without progress does not look
  successful.
- [x] A megalaunch ticket still gets one time budget across all its sessions,
  wrap-up included, and across a later relaunch in the same run.

Size
- [x] In `spawn_agent_session`, parameters no caller passes are removed,
  starting with `commit_log` and `validate_before_spawn`. `record_launch` is
  always true, so it goes too.
- [x] The PR reports line counts before and after for `launch.py`,
  `launch_script.py`, `recurring_runner.py` and megalaunch's `ticket.py`. Their
  total goes down.
- [x] The docs listed under Context describe the one rule.
- [x] `python -m pytest` passes and `coga validate --json` reports no errors.

### Proposed shape

`run_ticket` stays in `launch.py`. `launch_script.py` keeps finding and running
one script. No new module is needed, and `spawn_agent_session` does not move:
moving it would add a file without removing any code.

**Result.** Extend `LaunchResult` instead of adding a second type. It carries:

- `reason`: one of the outcomes above, or `handoff`, `refused`,
  `agent-refused`, `enter-failed`, `step-limit` or `budget-spent`
- `exit_code` and a one-line `detail`
- `session_kind`: how the last agent session ended, which delegation and the
  recurring timeout record need
- `launched`: whether a script or agent ran
- `entered`: whether `enter` ran for the step the loop stopped on
- `agent_seconds`: total agent time
- `cause`: the exception behind a refusal, if any

Megalaunch needs `launched` and `entered` together: it skips an old exit
failure only when both are false, and otherwise stops the queue. It needs
`cause` to choose its skip message. A blocked script step returns `blocked`
with `launched` false and exit code 2.

**Blocked at wrap-up.** When a session records a new ask and then times out,
`reason` is `blocked` and `exit_code` stays 124. Megalaunch reads the reason,
the shell sees the code, and recurring reads `session_kind`. All three report
what they report today.

**Time limits.** `limits` holds the liveness interval, the session limit, the
original budget and the seconds left. Both budget numbers are needed: wrap-up
is timed from the original budget, so with 600 s left of 3,600 it is due now.
The loop does the arithmetic that `QueueLimits.caps` does today and subtracts
what each session used. Megalaunch then subtracts `agent_seconds` from the
ticket's remaining budget.

**Step limit.** `max_steps` counts steps started. A script and an agent on the
same step count once. It is checked after the terminal and handoff checks, so a
ticket that finishes on its last allowed step is not a failure.

**Delegated periods.** Prepare the period and log `starting delegate` just
before calling `run_ticket`, not from a callback inside it.

**Scratch and signals.** Each caller opens one launch scratch scope and passes
it in. With `handle_signals`, the loop installs today's handlers just before the
first agent phase, not earlier: a script interrupted before that must still
raise `KeyboardInterrupt`, so that a recurring sweep stops. Ordinary and
recurring launch set it. Megalaunch must not.

**Kept as is.** The warning about a ticket that moved without a done signal
still samples the state just before the spawn. Trailing arguments still reach
every agent session in the chain. The preparation log line names its actor, so
megalaunch's `via coga megalaunch` suffix goes.

**Order of work.** Add `run_ticket` with its tests, switch ordinary launch,
then recurring, then megalaunch, and delete each old loop as its last caller
goes. Keep the suite green at each commit.

### Behavior that changes

Anything not listed here stays as it is. If the implementation finds another
difference, add it to this list and to the PR.

Where the copies disagree:

1. **A resumed session answers its blocker but does not finish the step.**
   Launch stops and megalaunch starts another session. The loop stops, because
   the session that cleared the blocker was expected to do the work.
2. **`--agent` on megalaunch.** Launch applies it to consecutive steps that
   declare `agent`. Megalaunch applies it to the first step only. The loop uses
   launch's rule.
3. **A blocked ticket that still needs preparing.** Megalaunch prepares it and
   launch does not. The loop prepares it, and it stays blocked.

Consequences of having one loop:

4. **Megalaunch checks owner scope and open asks once**, when it picks the
   ticket, instead of before every step.
5. **A later step whose agent is missing or cannot be worked out** ends ordinary
   launch with `refused` and exit 2. Today it prints a notice and exits 0.
6. **A script-first launch writes its preparation after `enter`**, not before.
7. **Megalaunch checks the agent CLI before `enter`**, so a missing CLI no
   longer stops the whole queue.
8. **A delegated period is prepared and logged before its delegate is
   checked.** If the delegate is refused, the period has still been prepared.
   It stays `active`, or the sweep blocks it with the reason, so it can be
   launched again. Checking the delegate twice would resolve its secrets twice.
9. **Recurring and megalaunch never assist an owner step**, including under
   interactive recurring conduct with an explicit agent override.
10. **Megalaunch checks recurring ownership and runs authorized frozen
    delegates through the bootstrap target** with the period’s queue limits.
    Only that target’s done signal permits period completion.
11. **Megalaunch uses the shared launch progress and audit messages.** The
    actor identifies megalaunch. The agent launch line records the operator
    and actual worker, and the preparation line loses its queue suffix.
12. **Signal handling lasts for one ticket.** Restoring handlers afterward
    lets a later period's first script still receive a keyboard interrupt.
    The hidden `--return-timeout` switch goes away with the old launch API.
13. **The decision uses the original ticket path.** A successful script
    can no longer redirect a launch by deleting a ticket whose slug is a
    prefix of another. The loop counts the script before reading the result
    and reloads config only for a handoff. A broken config cannot hide a
    recorded exit failure. The internal `ScriptPhaseResult` drops `cfg` and
    `ref` and carries a ticket only for failure reporting.
14. **A malformed blackboard produces a refusal.** Reading the prompt or
    blockers reports the cause and preserves a failing child's exit code.

Preserve megalaunch’s deletion behavior. A failed script that removes the
ticket fails the row. An agent that removes it completes the row even on a
nonzero exit. The loop retains the code for both and the queue stops after
an entered step loses its ticket.

### Out of scope

- `coga exit`, the done signal, the sentinel file, `COGA_SUPERVISED` and
  `COGA_EXPECTED_*`. They all stay.
- The script and environment helpers, which the first ticket owns.
- The quiet-agent check, wrap-up messages and the terminal supervisors.
- Megalaunch's selection, picker, blocker drain and start-branch handling.
- Recurring scheduling, publication and state handling.
- Windows native verification, which happens at release.

## Context

The symbols and callers below were rechecked against `main` at 927638a20, which
includes #1418, on 2026-12-25.

- **Helpers from #1418.** `task_env.clear_launch_env` removes the outer launch's
  task and supervisor variables. `task_env.clear_task_env` removes only the task
  ones. `process_relay.run_foreground_child` runs every script child and returns
  its normalized exit code. Use these; do not add others.
- **Line counts before this ticket**, at 927638a20: `launch.py` 2418,
  `launch_script.py` 683, `recurring_runner.py` 1151, megalaunch's `ticket.py`
  2628. Total 6880.
- **The three loops.** `launch._LaunchInvocation._supervise_steps`,
  `launch_script.run_script_chain`, and `_launch_chain` in
  `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py`. The first
  calls the second. The third repeats both.
- **Result users.** `LaunchResult` and `LaunchBail` are read by
  `commands/launch.py`, `commands/recurring.py`, `recurring_runner.py` and the
  packaged `retire/ticket.py`. The packaged `ticket/ticket.py` also catches
  `LaunchBail`. A refusal raises `LaunchBail` in ordinary
  launch, while megalaunch needs a row. Let `run_ticket` return `refused` and
  let `launch.launch` raise.
- **Preparation.** `readiness.prepared_copy` checks and prepares without
  writing. `launch._commit_launch_preparation` validates, writes and logs.
- **Exit failures.** `step_scripts.exit_failure` reads the recorded
  `## Step exit failure`. A command whose `exit` script failed still sends the
  done signal, so the step can have advanced while the handoff failed. That is
  why the check comes first.
- **Session publication** runs in the outermost `cli.main`, and in megalaunch
  after each ticket (`_publish_session`). Neither belongs in the loop.
- **Import direction.** Megalaunch may import `coga.launch`. Nothing in
  `src/coga/` may import a file under `resources/templates/`, so the mapping to
  summary rows stays in megalaunch.
- **Blocked tickets.** An attended launch resumes a blocked agent step that has
  open asks. A blocked script step refuses until `coga unblock --answer`.
- **Why `coga exit` was dropped.** Codex's command sandbox on Linux has its own
  process IDs, so a command inside it cannot signal the agent. The done signal
  is a file and does not have that problem. It also already ignores commands
  that act on another ticket. History is under Superseded designs on the
  blackboard.

### Docs to update

User topics under
`src/coga/resources/templates/coga/bootstrap/contexts/coga/`: `launch` ("The
step chain", which should state the rule), `script-tickets` ("Chaining"),
`megalaunch` (`--agent`, owner scope, log suffix), `recurring/delegation`,
`human-assist` and `lifecycle` ("Launch readiness").

Development topics under `docs/contexts/coga-dev/`: `internals/agent-spawn`
(cited, not attached, because this ticket rewrites it: read it whole before
changing the loop), `internals/compose`, `internals/activity-capture`,
`microkernel` ("Settled orchestration boundary"), `codebase` and
`testing/agent-trials`.

Find the rest with
`rg -l "run_script_chain|_LaunchInvocation|_supervise_steps|launch_with_before_spawn|_launch_chain|_harness_stop_reason" src docs/contexts tests`.

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, draft cleanup, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal draft has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: draft                          # CLI state: draft, active, in_progress, paused, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    agent: codex                           # Optional configured main agent; activation supplies the default if absent.
    contexts:                              # Optional facts to include in every launch; attach only what is needed.
      - service/retries
    skills:                                # Optional ticket-wide procedures, in addition to workflow step skills.
      - infra/testing-conventions
    workflow: code/with-review             # Draft reference or null; live tickets have the frozen mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts, skills, and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow must be selected before activation. Creation with --workflow, or
activation of a draft reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      steps:
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
          checkout: create-or-reuse        # Entry checkout: control, create-or-reuse, reuse-required, manual.
    step: 1 (implement)                    # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
There is no execution-mode field: a sibling ticket.py supplies a script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents activation while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

Machine-owned fields: delegate freezes a recurring parent's bootstrap/<name>
target; period_generation identifies its materialized run. Both belong only on
period tasks directly under tasks/recurring/. launch_generation is megalaunch's
session claim. Preserve these fields; do not add or clear them yourself.

BLACKBOARD (BELOW THE FENCE)
Keep current decisions and their reasons, verification, next actions, and
blockers here. Update current values in place instead of appending stale copies.

Optional ## Dev: branch: <name> when created; pr: <full /pull/ URL> when opened;
worktree: <path> only for a sandbox clone. One field per line, notes on separate
lines, omit unknown values. For multiple owned branches, the first branch is
the workflow branch.

Optional ## PR: one fenced YAML mapping of PR-preparation receipts (title,
author, head/base OIDs, review depth, files, review, checks). Record only actual
implementation and evidence, never placeholders; coga/pr-publication/
preparation owns the fields and the publishing workflow the review rules.

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->
## Dev

pr: https://github.com/FastJVM/coga/pull/1419
reviewed: d793474c21b0d1b156a91a28f66c44df955cedf2
branch: coga/v1-04-script-or-agent-one-executor-model-and-one
base: main
remote: origin

## Decisions

- 2026-12-25, owner: drop `coga exit` and keep the done signal; split the
  environment and script-runner work into
  `v1/one-child-environment-and-one-script-runner`, which goes first; keep both
  in v1, because a small surface is part of being hackable.
- 2026-12-25, owner confirmed changes 1–10, unchanged queue rows failed,
  headless inner 0 and sweep 2, preserving enter writes and retaining the
  queue’s executor-specific deletion outcomes. See Behavior that changes.
- 2026-12-25: a cold review of the rewrite was folded into the body. One
  suggestion was not taken: checking a delegate before preparing its period
  (change 8 says why).

## Implementation

Codex implemented the shared rule and caller policies in 80ef22475
(rebased to f1a857add). The owner decisions resolve the evaluator questions.
A separate last-executor field keeps an earlier agent from hiding a
later script failure when the ticket disappears.

## Peer review

Codex reviewed the full diff in a separate session. Both sessions used
Codex, so this counts as self-review. The packaged ticket-enter rebase
and range-diff confirmed the original patch on 8bf6f2374. Five additive
commits cover reproduced findings with regression tests. They pin the
original path on deletion, preserve exit codes on malformed blackboards,
exclude existing asks from timeout attribution, refuse an empty explicit
agent and count scripts before fallible handoff reads.

On d793474c2, 72 focused Python 3.11 checks passed. Python 3.12 ran the full
suite with 3405 passes and 27 skips. Validation found no errors. Native Windows and macOS checks are deferred to release.

## Open PR

Claude opened #1419 at the reviewed head d793474c2, using the PR script's
rendered title and body plus an attribution line. The script then reused it.
Main had moved only by a ticket-state commit, so no rebase was needed and the
receipts still apply. No tests were rerun in this step. The owner review is
next. Both author and reviewer were Codex, so no independent review exists.

## PR

```yaml
title: "Run scripts and agents through one ticket loop"
author: "codex"
author_evidence: "Codex implemented this change. The implement launch event records launch_agent=codex."
head: "d793474c21b0d1b156a91a28f66c44df955cedf2"
base: "8bf6f237472bcc879c0989a02b660c8598b38d0e"
depth: "deep"
rationale: "All three launch paths now share failure handling and write ordering. Review checkout changes, the delegate completion boundary and time accounting across relaunches. Both sessions used Codex."
implementation: "Ordinary launch, recurring and megalaunch use launch.run_ticket for step progression. Callers own admission, delegation and queue rows. One function persists launch preparation. Line counts fell from 2,418 to 1,534 in launch.py, 683 to 445 in launch_script.py, 1,151 to 1,122 in recurring_runner.py and 2,628 to 2,357 in megalaunch/ticket.py. Total 6,880 to 5,458, down 1,422."
deviations: >-
  Enter writes survive refusal. Headless handoffs return 0 internally and the sweep exits 2 for blocked or skipped work.
  Only ordinary launch permits owner assists. Megalaunch charges delegates to the period budget, requires the bootstrap done signal and fails unchanged rows.
  LaunchResult.executor preserves deletion outcomes. Failed script deletion fails the row and agent deletion completes it even on nonzero exit.
  The queue shares launch audit wording. Handlers are restored per ticket and the hidden --return-timeout option is gone.
  The loop checks the original path and reloads config only for script handoff. ScriptPhaseResult drops cfg and ref and carries a ticket only for failure reporting.
  Malformed blackboards produce refusals with the underlying cause and preserve child exit codes.
limitations: "Agent sessions were simulated on Pop!_OS 24.04 LTS. Python 3.11 coverage was focused. The full suite ran on Python 3.12. Native Windows and macOS checks are deferred to release."
files:
  docs/contexts/coga-dev/codebase/SKILL.md: "Point readers to the one step loop."
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: "Correct launch and delegation implementation references."
  docs/contexts/coga-dev/internals/activity-capture/SKILL.md: "Distinguish the session record from the queue outcome at timeout."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Describe the shared run contract and the single-session API."
  docs/contexts/coga-dev/internals/compose/SKILL.md: "Keep prompt-only dispatch separate from execution."
  docs/contexts/coga-dev/microkernel/SKILL.md: "Describe core orchestration and caller-owned policy."
  docs/contexts/coga-dev/testing/agent-trials/SKILL.md: "Update the trial guidance for the shared entry point."
  src/coga/commands/bump.py: "Point the lifecycle comment at the shared decision rule."
  src/coga/commands/launch.py: "Dispatch reports and readers separately from ordinary work."
  src/coga/commands/recurring.py: "Send recurring list directly to read-only dispatch."
  src/coga/launch.py: "Own step routing, preflight, preparation, limits and child results."
  src/coga/launch_script.py: "Find and run a single script with resolved secrets."
  src/coga/recurring.py: "Point the delegate contract at its runner."
  src/coga/recurring_runner.py: "Prepare periods, require bootstrap completion and interpret results."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/human-assist/SKILL.md: "Limit explicit assists to initial attended launches."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "Define the order of checks, phases and outcomes."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Document when preparation persists."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Explain queue policy, overrides, audit and outcomes."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/delegation/SKILL.md: "Explain the period write boundary and done signal."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md: "Link open-step handoff to the shared chain rule."
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py: "Route admitted work and delegates through the loop, debit budgets and map queue rows."
  src/coga/resources/templates/coga/bootstrap/retire/ticket.py: "Use the simplified ordinary launch API."
  tests/packaged_code.py: "Update the spawn patch example."
  tests/test_format_bridge.py: "Exercise migration admission at caller boundaries."
  tests/test_launch.py: "Exercise ordinary and bootstrap outcomes and the new call signatures."
  tests/test_launch_script.py: "Cover precedence, preflight writes and script handoff through run_ticket."
  tests/test_megalaunch.py: "Exercise queue overrides, ownership, deletion rows and time limits."
  tests/test_recurring.py: "Cover delegated periods, queue authorization, timeouts and headless refusal."
  tests/test_retire.py: "Use the current launch contract in retirement tests."
  tests/test_session_exit.py: "Exercise publication around a ticket result."
  tests/test_step_scripts.py: "Keep hook ordering and exit failures covered through the shared executor."
  tests/test_ticket_enter_exit.py: "Exercise branch restoration and queue stops with shared spawning."
review:
  reviewer: "codex"
  kind: "self"
  status: "passed"
  head: "d793474c21b0d1b156a91a28f66c44df955cedf2"
  base: "8bf6f237472bcc879c0989a02b660c8598b38d0e"
  detail: >-
    Codex reviewed the full 32-file diff against origin/main in a fresh session, reproduced failures with regression tests and reviewed the five corrective commits.
    The original patch survived rebase unchanged. The fixes prevent prefix retargeting after deletion, lost child codes on malformed blackboards,
    false new asks at timeout, silent fallback on an empty agent override and lost script attribution on handoff errors.
    Checked entry points, preparation writes, budget and queue stops, recurring ownership and signal-gated completion. No outstanding must-fix findings.
checks:
  - command: "TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest"
    status: "passed"
    head: "d793474c21b0d1b156a91a28f66c44df955cedf2"
    base: "8bf6f237472bcc879c0989a02b660c8598b38d0e"
    detail: "Pop!_OS 24.04 LTS, Python 3.12.12, 3405 passed, 27 skipped, 0 failed in 277.83s."
  - command: "TERM=dumb PYTHONPATH=$PWD/src \"$TMPDIR/review311/bin/python\" -m pytest -q tests/test_{launch,launch_script,megalaunch,recurring,step_scripts,ticket_enter_exit}.py -k 'run_ticket or nonzero_script_exit or script_phase_receives or removed_by_child or picked_delegate or delegated_enter or delegated_preflight or reloaded_after_script or agent_override or budget or exit_failure or reloaded_after_enter or reloads_config_after_enter'"
    status: "passed"
    head: "d793474c21b0d1b156a91a28f66c44df955cedf2"
    base: "8bf6f237472bcc879c0989a02b660c8598b38d0e"
    detail: "Pop!_OS 24.04 LTS, Python 3.11.15 in a scratch venv, 72 passed, 670 deselected, 0 skipped or failed in 9.29s."
  - command: "TERM=dumb PYTHONPATH=$PWD/src .venv/bin/coga validate --json"
    status: "passed"
    head: "d793474c21b0d1b156a91a28f66c44df955cedf2"
    base: "8bf6f237472bcc879c0989a02b660c8598b38d0e"
    detail: "Pop!_OS 24.04 LTS, Python 3.12.12, 149 OK, 0 errors and 2 unrelated large-blackboard warnings in 0.459s."
  - command: "git diff --check origin/main...HEAD"
    status: "passed"
    head: "d793474c21b0d1b156a91a28f66c44df955cedf2"
    base: "8bf6f237472bcc879c0989a02b660c8598b38d0e"
    detail: "No whitespace errors in the reviewed diff."
```

## Evaluator review

**Needs owner decisions before implementation.** The body sections compose,
the frozen workflow fits, and one shared loop with queue policy in the
packaged ticket is a coherent PR. The four files total 6,880 lines as stated.

### Must fix, highest impact first

1. **Decide how megalaunch handles a frozen delegate.** Change 8 can leave
   an active period ready for a later sweep or pick. Packaged
   `bootstrap/megalaunch/ticket.py` (`_tasks_in_service_order`,
   `_candidate_result`, `_launch_chain`) includes `tasks/recurring/` and can
   spawn on the period itself. Its ticket owner filter does not enforce
   `recurring_runner.recurring_owner_refusal`. Ordinary launch routes the
   frozen target in `src/coga/launch.py` (`_prepare_target`). With those checks
   outside `run_ticket`, say which caller owns them here. Test a selected
   period with a different configured recurring owner and an authorized
   pick. Either explicitly skip with a remedy or route the authorized run
   through delegation with queue limits. A period session must never stand
   in for the bootstrap done signal.

2. **Separate the headless launch result from the sweep exit.** The exit-0
   criterion contradicts the existing command contract. In
   `src/coga/launch.py`, `_run_initial_script` can return 0 with the caller's
   refusal after a script leaves work open. In `src/coga/recurring_runner.py`,
   `_launch_period` blocks that run and `run_recurring_scan` exits 2. An
   agent-only refusal at scan admission also exits 2 without creating a run.
   Specify `agent-refused`/0 for the inner result and retain both outer
   assertions in `tests/test_recurring_enter_exit.py::test_autofix_with_problem_lines_and_no_tty_is_blocked_with_its_worklist`
   and `tests/test_recurring.py::test_headless_sweep_writes_a_skipped_line_for_an_agent_refusal`,
   or explicitly approve a sweep behavior change.

3. **Specify queue outcomes when a failed child deletes its ticket.**
   Decide gives both executors `gone` plus the nonzero code. Today
   `_launch_chain` fails a script exiting 17 before checking deletion, but
   reports a deleted task as completed before checking the agent's code.
   `megalaunch()` exits 1 only for a failed row. Mapping by reason alone
   would hide the script failure too. Recommend `failed` with the code for
   both, `completed` for clean deletion, and preserving the stop after
   `enter`. Test rows and queue exit alongside the loop results. Keep the
   explicit wrap-up `blocked`/124 exception.

### Recommendations

- Bound the unchanged-bytes assertion to launch-owned writes. Packaged
  `workflows/_scripts/git/ticket-enter/run.py:enter` can record `## Dev`
  before secret or command checks. Test that an entered refusal preserves
  that record without adding preparation or launch audit.
- Record the recurring assist change. Today `launch_recurring_period`
  forwards an override and `_refuse_human_handoff_launch` accepts it.
  Test the proposed owner-first refusal for recurring with `--agent`,
  including interactive conduct, alongside the megalaunch case.

### Baseline verification

Pop!_OS 24.04 LTS, Python 3.12.12, `7b4079f50a63a54e9dead17770459f192e68da48`.
9 passed, 543 deselected, 0 skipped or failed in 4.19s.

```bash
TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q tests/test_{recurring,recurring_enter_exit,launch_script,step_scripts,repl_supervisor,megalaunch}.py -k 'headless_sweep_writes or autofix_with_problem_lines or nonzero_script_exit_survives or late_done_signal or delegated_preflight_refusal or budget_handoff_blocks or megalaunch_preserves_launch_preparation'
```

## Superseded designs

### 2026-12-25 — One PR that also replaced the done signal with `coga exit`

Superseded by: the current Description, plus
`v1/one-child-environment-and-one-script-runner`.
Reason: the spec described the tree before v1/03. Its session-end half could
not work from inside Codex's Linux sandbox, and the owner dropped it.

The plan was for the supervisor to pass the agent's PID as `COGA_AGENT_PID`, and
for a new `coga exit` command to send SIGTERM to that PID if it was an ancestor
process. `bump`, `mark` and `block` would then only write the ticket, and the
sentinel file, `COGA_SUPERVISED` and `COGA_EXPECTED_*` would go. It also planned
new `executor.py` and `agent_session.py` modules and one `child_env()` builder.
The owner's original reason (2026-11-19) was that a coordinator session changes
other tickets without ending. The done signal already ignores other tickets.
The full text is in Git: `git show df1d2c678:coga/tasks/v1/04-script-or-agent-one-executor-model-and-one-launch/ticket.md`.

#### Open Questions

Design step, 2026-11-20. Recommendations first; the owner decides in review-design.

1. **Delegated recurring period completion without a done signal.** Today
   `recurring_runner` finalizes a delegated period only on launch kind `done`
   (from `coga mark done bootstrap/<name>`). With `coga exit` the supervisor
   cannot tell "agent finished" from "human closed it". Recommend: mark the
   period done when the delegate session ended without a timeout and with
   exit 0 or SIGTERM (`ended`), and leave it `in_progress` on a crash or
   timeout as today. Alternative: export the period slug to the delegate so
   it runs `coga mark done <period>` itself before `coga exit`.
2. **`coga mark done bootstrap/<name>`.** Under "mark only writes the ticket"
   it has nothing to write. Recommend refusing it with a pointer to `coga
   exit` (the spec assumes this). Alternative: keep it as an audit-only line
   that does not end anything.
3. **Megalaunch `unchanged` = `stopped`, not `failed`.** With an explicit
   `coga exit`, an agent or human ending a session without a bump is an
   ordinary stop. Confirm. This changes megalaunch's summary counts. Check
   whether dependency retry keys on `failed` before implementing.
4. **`coga exit` in core.** It reads the supervisor's `COGA_AGENT_PID`
   contract, which must be co-versioned with the package, so the spec puts it
   in `src/coga/commands/` and lists it under microkernel "Open command
   placements". Confirm.
5. **`COGA_SUPERVISED` → presence of `COGA_AGENT_PID`, and `COGA_EXPECTED_*`
   → `COGA_TASK_TICKET` / `COGA_TASK_STEP` / new `COGA_AGENT`.** Coga skills
   or adopting repos that read the old names break. The packaged
   `script-tickets` and `lifecycle` topics document them. Accept the rename
   with no compatibility alias? Recommend yes (pre-1.0).

#### Design notes

- Spec written against the pre-v1/03 tree (branch at c18dbdd0d). Implement
  only after v1/03 merges; its review-design is still open. Evaluator items 2
  and 4 there (legacy `implement` fallback, `run:` dispatch in megalaunch and
  delegation) overlap §5/§6 here. If v1/03 resolves `run:` dispatch through
  the old loops, this ticket moves it into `run_ticket`.
- Considered and rejected: signalling the supervisor (`COGA_SUPERVISOR_PID`)
  instead of the agent, because the owner chose the agent PID. Also rejected:
  setting `COGA_AGENT_PID` from the parent after spawn, because the child env
  is fixed at exec. The fork-child-sets-own-PID approach needs no new
  primitive.
- Ancestor check in `coga exit`: a Linux command sandbox with its own PID
  namespace (for example bubblewrap) would otherwise make `os.kill` hit an
  unrelated in-namespace PID. Refusing non-ancestors makes the sandbox case
  fall back to the message.

#### Evaluator review

**Verdict.** Still needed, but not ready to implement. The three step loops, the mode flags and the scattered environment scrubs all still exist. The spec describes a tree that is gone, though: `in_progress`, `draft` and `paused` were removed, megalaunch moved to an edge `ticket.py`, and enter/exit scripts, session publication, liveness checks and per-ticket budgets were added. The `coga exit` half has a verified failure: Codex's Linux sandbox uses its own PID namespace, so the signal cannot reach the agent. Respec against current main, split the ticket, and gate `coga exit` separately.

Checked by reading source and one local sandbox probe. The test suite was not run. Inferences are marked.

##### Status of each part

| Part | Today | Class |
| --- | --- | --- |
| One loop | Three: `launch._LaunchInvocation._supervise_steps`, `launch_script.run_script_chain`, `_launch_chain` in `bootstrap/megalaunch/ticket.py` | To do |
| Megalaunch runs scripts | `_launch_chain` calls `run_script_phase` and chains without an agent | Done |
| Script spawn | Three functions, six branches: `run_script_phase` (3), `run_hook_script` (2), `run_bootstrap_script_help` (1). The clone site is gone | Rework |
| Child env | Seven scrubs outside `apply_task_env`: the three functions above, megalaunch `invoke_ticket_authoring`, close-merged `mark_done`, `session.session_exit_env`, `recurring_checkout.detach_from_invoker` | Rework |
| Agent executor module | `spawn_agent_session` is shared but still in `launch.py` | To do |
| Single `in_progress` writer | Status and `mark_in_progress` are gone | Obsolete |
| Prompt-report, read-only | Read-only already branches off in `launch.launch`; prompt-report is still a flag inside `_LaunchInvocation` | Partly done |
| Delegation | The second `_launch` pass is gone; `launch_with_before_spawn` and its callback remain | Partly done |
| Done-signal removal | Machinery intact and now used more widely | Rework, owner decision |
| Dead code | `_prospective_assist_ticket`, `_routing_identity` and `_RecomposeAfterLaunchPublication` are gone. In `spawn_agent_session`, `commit_log` is unused and no caller passes `validate_before_spawn` | Mostly done |

##### Must fix before implementation

1. **`coga exit` cannot end a sandboxed Codex session.**
   - Evidence: `codex sandbox -- sh -c 'readlink /proc/self/ns/pid'` (codex-cli 0.180.0, this machine) reported a different PID namespace from the host, with the shell as PID 2. That a launched agent's command tool behaves the same is inferred.
   - The spec's ancestor check would then always print the fallback message. Today's sentinel is a file, so it does not depend on PIDs.
   - Scenario: Codex bumps, then `coga exit` does nothing. Plain `coga launch` has no default idle limit, so it waits for a human. In megalaunch, `repl_checks.Watch` asks the quiet agent a question; an agent that answers stays alive until the budget ends. The `timeout` then stops the chain although the step advanced.
   - The settled premise that "the idle limit closes it" predates `Watch`.
   - Resolution: make the sandbox probe a precondition, not a late acceptance criterion. If it fails, keep a file channel.

2. **Externally caused SIGTERM breaks exit classification.**
   - `_classify_exit` reports an unrequested SIGTERM as `crash`, 143. `launch._session_outcome_status` maps `crash` to `failed`, and usage capture then records `failure_output`. Unless `ended` is threaded through both, plus `usage.ExitKind`, every normal session logs as a failure.
   - `_TTY_SANITIZE` is written only when `sent_term` is true. The spec's claim that it "already resets the terminal after a kill" is false for `coga exit`.
   - Process-group kill and SIGKILL escalation are also lost, so an agent that ignores SIGTERM stays open.

3. **Delegated completion would report false success.** `_run_delegated_task` completes a period only on kind `done`. `prompt-queue.md` and `recurring/delegation` tell an unfinished delegate to withhold done and wait for timeout. Open Question 1 recommends accepting exit 0 or SIGTERM, so a human `/exit` or an outside `kill` would mark the period done. That violates fail loud. Resolution: require an explicit completion record.

4. **"Supervised" changes meaning.** The spec equates it with the presence of `COGA_AGENT_PID`, set by the supervisor for every agent. `bootstrap/ticket/ticket.py` spawns authoring against a real task without `COGA_SUPERVISED`. Under the new rule, `coga owner` would refuse in authoring, the stale-step guard would arm, and completions would be credited to the agent. Resolution: carry a separate witness, or exempt authoring explicitly.

5. **Enter/exit scripts are missing from the loop.**
   - `run_enter_before_step` can switch branches, after which config, ticket, operator and script must be re-read. This contradicts "each iteration reads the ticket once" and "one `resolve_operator` per step".
   - `step_scripts.exit_failure` must stop the chain even when the step advanced. The §2 rule "step changed: start the new step" would run on from a failed handoff.
   - Resolution: put enter, reload and the exit-failure check into §2 and the pseudocode.

6. **`run_script()` would lose failure evidence.** `_run_teeing_stderr` keeps a redacted traceback for the audit log, which `recurring/autofix` reads. Hook scripts use `_relay_stderr`. The spec's signature has only `timeout` and `capture`, and `run_foreground_child` captures nothing. Its justification, the clone sweep, no longer exists. Resolution: replace those parameters with a stderr line callback, and cover `run_hook_script`.

7. **`child_env()` cannot always call `build_launch_env`.** Step scripts, the session exit and authoring use `config.step_script_env`, which removes launch credentials without resolving any. `build_launch_env(cfg, None)` does not strip an outer launch's scoped secrets. Resolution: specify two credential policies.

8. **`LoopOptions` and `LoopResult` are too small for megalaunch.**

| Landed since | What the loop must carry |
| --- | --- |
| Enter/exit | Tmp scope, reloaded config, whether enter ran, `enter-failed` and `exit-failed` reasons |
| Budgets (`QueueLimits`) | Per-session limit and wrap delay computed before each spawn; `elapsed_seconds` returned after |
| Liveness and wrap-up | Interval, wrap delay, timeout reason |
| Failed exec | An `exec-failed` reason, which stops the queue |
| Launch tmp scope | Exactly one per chain, opened by one named owner |
| Session publication, start-branch return | Stay in megalaunch, after the loop returns |
| Read-only | Stays outside, with `sweep=False` |
| Import direction | Megalaunch may import `run_ticket`; core may not import megalaunch, so result mapping stays at the edge |

   One scalar `max_session` cannot express a budget that shrinks across sessions.

9. **Two loops disagree and the spec does not choose.** If a resumed session unblocks but leaves the step open, `_harness_stop_reason` stops, while `_launch_chain` sees a changed `(status, step)` and relaunches. `_changed()` is undefined. State which wins.

10. **Stale or untestable acceptance criteria.**
    - Delete the `in_progress` writer criterion, the `paused` stop reason and `_start()` activation. The live equivalent is one launch-preparation writer; today there are three (`launch._commit_launch_preparation`, megalaunch `_write_preparation`, `start_period` in `recurring_runner`).
    - Remove or repoint `coga_edge/megalaunch`, `recurring_clone`, `authoring.invoke_ticket_authoring`, `commands/ticket.py`, `claimed_session`, `_prospective_activation_identity` and `bootstrap/address-pr-comments`.
    - The env grep fails today in `session.py`, `recurring_checkout.py`, megalaunch and close-merged.
    - The sentinel grep must also cover `git/push-and-open-pr/run.py` and `code/merge-pr/run.py`, which import `deferred_done_marker`.
    - "`repl_supervisor` imported only by `agent_session`" conflicts with the authoring script's use of `AgentCliNotFound` and with the ban on re-exports.
    - Add `bootstrap/merge-prs`, `coga/changing-coga`, `prompt-attended.md` and the `repl_checks.challenge` text to the update list.

##### Does the ordering hold?

Mostly. `bump`, `mark` and `block` run the exit script before returning, so a later `coga exit` follows it. Session publication runs in the outermost `cli.main`, after the agent has gone. One trap: these commands exit non-zero when the exit script fails, yet still signal done. An agent running `coga bump && coga exit` would never exit in that case. The prompt must say to run `coga exit` regardless.

##### Owner decisions

1. **Keep the settled `coga exit` design?** Its stated reason was that coordinator sessions change other tickets without ending. The slug-scoped sentinel already ignores other tickets. With the sandbox result, I recommend keeping the sentinel for now and reopening this one decision.
2. **Open Questions: all five are still live.**
   - 1: reject the current recommendation (see must-fix 3).
   - 2: refusing `mark done bootstrap/<name>` reverses the 2026-11-17 decision recorded in `coga-dev/microkernel`, "Settled orchestration boundary".
   - 3: megalaunch checks `counts["failed"]` after a run, so `stopped` could let a no-progress run look successful.
   - 4: `coga-dev/microkernel` says all placements are settled, and `v1/README.md` requires that table empty before ticket 14. Record `coga exit` as settled, not open.
   - 5: the rename also reaches packaged scripts and any local forks of them (fork impact inferred).
3. **Is this still a v1 blocker?** `v1/README.md` places 04 before publication. `launch.py` is now 2,418 lines against the 4,631 cited, so part of the original pressure has gone.
4. **Split the ticket?** See below.

##### Recommended split

1. **Environment and script spawn** (§1, §2). No behavior change. Delivers one scrub list and one script runner that keeps stderr evidence.
2. **One loop** (§4 to §7), after 1, keeping today's done signal. Delivers `run_ticket`, callers instead of flags, and megalaunch on the shared loop. Move the agent module in its own first commit.
3. **Session end** (§3), after 2 and only if the probe and owner decision support it. It can be canceled without affecting 1 or 2.

As one PR, a session-end regression would be hard to separate from a loop regression.

##### Optional

- **Workflow.** `code/design-then-implement` fits. The legacy `checkout` keys only warn. The frozen `open-pr` step still has instructions in the current workflow, but spends an agent session where `push-and-open-pr` is now a script. New sibling tickets would get the current snapshot.
- **Blockers.** Both open asks concern old checkouts. Answer them with `coga unblock` before relaunching.
- **Contexts.** The attached three are right. Attach `coga-dev/internals/agent-spawn`, which owns the supervisor contract being rewritten. Cite `coga-dev/microkernel`, `coga/lifecycle` and `coga/megalaunch`.
- **Prompt size.** No layer exceeds 40%. Description is the largest at about 32%, and a split would shrink it.
- **Sizes as justification.** None found. Module sizes are labelled navigational, and the `wc -l` criterion only reports. Refresh or drop the old numbers.
- **Principles.** The ancestor check across `/proc`, `ps` and Toolhelp is new per-platform code whose main outcome in a sandbox is a fallback message. That sits poorly with "do not write code to work around a rare case" and the thin-overlay principle.

## Blockers

- [x] [2026-11-20 17:18] [agent:codex] id=20261120T171827 Relaunch evaluate-design from a clean, current main checkout. The supplied checkout is on refresh-v1-microkernel-readmes-after-retro, with an unmerged implementation commit for refresh-the-v1-microkernel-task-readmes-after-the still in progress. Its ticket and log modifications already match fetched origin/main. Preserve that branch and its commit when returning the checkout to main.
  resolved: [2026-12-25 22:41] [human:nicktoper] Use the current main checkout. The earlier checkout problem is gone, and #1418 is merged.

- [x] [2026-12-03 13:16] [agent:codex] id=20261203T131624 Please confirm that evaluate-design may use the ticket branch entered from current main at 5f7d07e35 with existing task, log, reminder and autofix changes, or provide the clean checkout requested earlier. The README branch still exists and git cherry confirms main contains the patch from 258ca14c7.
  resolved: [2026-12-25 22:41] [human:nicktoper] Use the current main checkout. The earlier checkout problem is gone, and #1418 is merged.


---

## Blocker reminders

- 72a2466b5f57 last_reminded: 2026-11-23 14:48

- e12779d40e24 last_reminded: 2026-12-04 10:46
