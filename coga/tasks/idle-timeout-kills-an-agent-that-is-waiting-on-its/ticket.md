---
title: Megalaunch asks a quiet agent before stopping it, and caps a task at 1 h with
  a handoff
status: active
owner: nicktoper
created: 2026-12-18 23:12
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
  - name: review-design
    assignee: owner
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
step: 7 (review)
agent: claude
contexts:
- coga-dev/principles
---

## Description

A quiet agent can be waiting on useful work. On 2026-12-18 megalaunch
killed a three-hour gem5 campaign after 900 seconds of silence. The ticket
stayed active without a handoff. Ask the agent before stopping a quiet
REPL. Give unattended work a predictable end even if the agent keeps
answering or its UI keeps redrawing.

The owner chose a reversed-code reply over a tool call and a one-hour
megalaunch budget per ticket per run (2026-12-21 and 2026-12-22). Longer
work belongs in an attended `coga launch <ticket>`. A cooperative agent
leaves a handoff and blocks for a human. A forced stop must say why.

### Acceptance criteria

- [x] Ship the terminology change as the **first implementation commit**.
  Replace `--idle-timeout`, `COGA_REPL_IDLE_TIMEOUT`, `[launch].idle_timeout`
  with `--liveness-interval`, `COGA_REPL_LIVENESS_INTERVAL`,
  `[launch].liveness_interval`. Replace `--max-session`,
  `COGA_REPL_MAX_SESSION`, `[launch].max_session` with `--session-limit`,
  `COGA_REPL_SESSION_LIMIT`, `[launch].session_limit`. Reject each obsolete
  spelling before launch with a message naming its replacement, even alongside
  the new one. No aliases. Check flags with separate and attached values,
  both config files and environment overrides. Preserve arguments after
  `--`. Rename internal names, prose, fixtures and tests too. Run
  `git grep -niE 'idle.timeout|max.session' -- . ':!docs/archive/**' ':!coga/tasks/**' ':!coga/log/**'`.
  Only migration diagnostics and the spellings needed to reject them may
  match. Review live task-tree documentation such as `coga/tasks/blocks/README.md`
  separately. Leave historical tickets and audit lines intact.
- [x] On POSIX, every supervised REPL with an armed interval asks after
  that much quiet. A fresh, correct reply keeps the same session alive and
  rearms the interval. Test two successive checks, both real reply shapes
  below, quoted prompts, echo, a previous code, wrong replies, fragmented
  bytes, redraws and human input. Verify Claude resumes its background
  wait. See live evidence below.
- [x] A silent agent and one that starts redrawing after the check both
  time out 120 s after the first submission without a match. Only one
  Enter retry occurs. No supervisor keys go to a session with a matching
  sentinel, pending Coga command, terminal release or teardown in progress.
  Exercise these races between keys as well as at the initial trigger.
- [x] Megalaunch gives each ticket 3,600 s of agent wall time by default
  on POSIX. Exercise a sweep, directory run, dependency relaunch, explicit
  pick, two tickets and a fresh invocation. For example, after 2,400 s
  the same ticket has 1,200 s left even across a long script. With an
  explicit 900 s session limit the next session gets 900 s. Advancing a
  step, emitting output and answering a check cannot replenish the budget.
- [x] Every armed POSIX session limit requests wrap-up once, including
  on a busy turn and on a plain launch with an explicit flag. Test the
  default request at 3,000 cumulative seconds, a short limit, a late
  step, exhausted time, and overlap with a check. A cooperating task
  records progress, remaining work, surviving PIDs if any and the precise
  resume command on its blackboard. Its ordinary `coga block` leaves an
  open ask and a `blocked` queue row. No automatic retry. Ignoring the
  request produces a `failed` row at the limit, even under continuous output.
- [x] Both forced stops produce supervisor kind `timeout`, exit 124 and
  the specific safe reason below. Verify the launch console, queue summary,
  ticket event and direct and delegated recurring paths. Preserve real
  crash classification and late sentinel evidence. A stubborn child and
  a separate session holding the PTY slave cannot stall teardown.
- [x] Cover default, override, disarm and native Windows cases below.
  Preserve unattended Codex approval settings. Ship the topic, template,
  prompt and README updates with the implementation. Record Linux suite
  and validation results per `coga-dev/testing/verification`. Native Windows
  and macOS verification is due at release.

### Proposed shape

#### Settings and accounting

Use seconds. Plain attended launch remains flags-only with both off by
default. Megalaunch and recurring resolve each existing setting from
environment, then shared config, then caller default. Preserve recurring's
900 s unattended interval, no interactive interval by default, and no
default session limit. Megalaunch also defaults to 900 s. Nonpositive
values disarm only the named setting. Keep existing parsing rules for
the renamed settings. Give stale names explicit migration errors before
generic unknown-key handling or resolution.

Add `COGA_MEGALAUNCH_TASK_BUDGET` over shared
`[launch].megalaunch_task_budget` over the queue's own 3,600 s default.
Reject malformed or nonfinite new budgets. Distinguish absent from
explicitly disabled. Keep the default and accounting in the packaged
megalaunch ticket. Do not restore the retired `[megalaunch]` table.
Resolve once per run. A zero budget setting disables the queue cap only.
A zero session setting leaves the queue cap intact.

In the queue functions mapped below, share one in-memory remaining-time
map keyed by full `ref.id_slug` across every route into the chain. Debit
actual monotonic time from agent spawn through exit, including waits and
any lifecycle command inside that session. Exclude preparation, usage
capture, separate enter, ticket and workflow scripts, publication and
the picker's preparatory authoring interview. Return elapsed time from
the supervisor through the spawn result. Pass the smaller armed cap to
each spawn, keeping exhausted time distinct from disabled. Do not persist
a clock in the ticket.

On POSIX, reserve the last 600 s of each original cap for handoff (half the cap
when shorter than 1,200 s). Compute the earliest wrap time across armed
caps, subtracting previous agent time from the task clock only. If a
step enters with positive time left but already in that window, give the
agent the wrap-up instruction in its initial prompt and no new work.
This avoids racing startup with injected keystrokes. Keep the remaining
hard limit. At zero remaining, never spawn another agent. If a successful
advance used the last instant, honor an already terminal, blocked or human
handoff. Otherwise report `failed` with `session limit exhausted` and
the resume command. Never fabricate an agent handoff. Keep existing
checkout recovery and step-count gates.

Native Windows gets no default task budget, no synthetic input and no
quiet checks. Preserve explicit interval refusal on launch and the queue
warning for an armed interval. Explicit session limits and explicitly
enabled queue budgets are hard caps there. Leave the non-TTY fallback alone.

#### POSIX loop and liveness reply

Drive deadlines in the existing select loop. Never sleep through input,
sentinel polling or process exit. Service ready input and output before
declaring quiet. Human stdin and PTY output count in the normal watching
state. Supervisor writes never update activity. During a check, ignore
echo, redraws and other traffic for both grace and rearming. Use monotonic
time for all intervals. Only the displayed last-answer time uses local time.

1. After the interval, send Esc, wait 3 s, type the following as one line,
   let the TUI process the paste for about 1.5 s, then send Enter. Start
   the 120 s deadline at that Enter. Retry Enter once at +8 s if unanswered.
   Use a fresh sample of eight distinct letters from
   `ABCDEFGHJKLMNPQRSTUVWXYZ` (29,654,190,720 possibilities). Distinct
   letters prevent palindromes. Never put the reverse in the request.

   > Coga liveness check. Reply now on one line with {code} in reverse order, then a few words about your work or wait, ending with a period. Start the status with DENIED if a permission request was just denied. No tools for this reply. Then continue, including any wait. If finished, run coga bump, mark or block as appropriate.

2. Match only PTY output received after submission. Keep bounded scratch
   for the current check, retaining partial UTF-8 and escape sequences
   across reads. Strip controls, escapes and whitespace for an exact,
   case-sensitive reversed-code match. Also assemble text by absolute
   cursor row and column for cursor-addressed writes. Overwrite repainted
   cells, honor erases and ignore intervening writes to other rows.
   Keep the ordinary stream path for plain output and line wraps. Do not
   accept a loose subsequence or strip arbitrary intervening letters.
   Discard matching state at the next challenge. This distinguishes a
   reply from echo, without authenticating the agent.
3. Accept at the code match, cancel retry and grace, and start the next
   quiet interval then. Capture the short following status separately
   through its final period. Drop ambiguous or incomplete text. Count
   `DENIED` at the start of the status once per accepted answer and label
   the count `reported denials`. A redraw cannot increment it. An Esc
   at an empty prompt, interruption or unanswered check proves no denial.
   Do not add a separate stop threshold for retries.
4. Check completion before **each** write, including retries. Matching
   sentinel or eligible terminal backstop wins first, then hard deadline,
   wrap-up, unanswered check and ordinary quiet trigger. While
   `completion_pending` is true, suppress writes and the terminal backstop,
   keep polling and never extend the hard limit. Re-evaluate when clear.
   An expired unanswered grace still bounds a stalled command. On wrap-up,
   cancel check timers and suppress further checks. Avoid overlapping
   pastes by skipping a new check when wrap-up falls within its 4.5 s
   send sequence. If pending completion delays an already typed check,
   finish submitting it once clear before injecting a different request.
   Never append one request to the other.
5. Treat a real keystroke during injection as an interruption. Cancel
   unsent keys, including retry, and tell the operator. Avoid submitting
   a human draft. Defer injection while printable human input remains
   unsubmitted, clear that guard on Enter or explicit cancellation, and
   keep any armed grace and hard deadline running. Exclude terminal
   protocol replies from draft tracking. Document that a draft can defer
   checks and a wrap request. Do not reconstruct the TUI editor.

#### Wrap-up and stop reporting

Use Esc and the same 3 s / paste / 1.5 s / Enter sequence for wrap-up,
with no retry. Both agents handled typed-ahead requests in the live test,
but Esc also interrupts a long turn and dismisses a possible approval
dialog before submission. The cost is possible interruption of a running
tool. Preserve Codex's configured approval policy everywhere. Never inject
`-a never` in argv or the template. A continuously redrawing dialog can
consume the budget. The hard deadline stays fixed even if submission
cannot finish. For an ordinary ticket substitute its full slug below.

> Coga session limit approaching. Stop new work. Write a blackboard handoff with what ran, what is still running and its PID, and how to resume with coga launch <ticket>. Detach only jobs that must survive. Then run coga block --task <ticket> --reason "session limit: resume with coga launch <ticket>".

The explicit limit authorizes this handoff even for an attended launch.
Use the ordinary block command and workflow exit. Keep this ask out of
automatic dependency resolution. A human can resume via plain launch.
Record unknown PIDs or interrupted work honestly. Never claim detachment
succeeded without evidence. A stateless bootstrap target has no blackboard
or blocker. Request a final progress report and the target's declared
completion if finished. For unfinished delegated work, avoid a false
success signal. Let the enclosing runner handle the unfinished period
through its existing timeout path.

Use one reason throughout, for example `no answer to liveness check
(quiet 900s, grace 120s, reported denials 2, last answer 14:02 "waiting on gem5 grid")`
or `session limit reached (1200s, reported denials 0)`. Include the effective
limit, omit missing last answers and keep the reason within 240 characters
including the status. Normalize terminal controls and line endings on both
text and configured secrets. Redact before whitespace folding and clipping.
Suppress unsafe status when secret values are unknown or a capture boundary
could split one. Remove controls and line breaks and neutralize Slack
mentions and markup. Test a secret crossing the display cut, multiline
values, a forged blocker line and an incomplete status. Never echo raw
reply text into watcher diagnostics. Keep actual injected requests out of
human request and turn counts.

On timeout start existing group TERM then KILL escalation. Poll the
direct child with nonblocking wait during teardown, even if the slave
remains open. Save its status and reap exactly once. Keep escalation
alive if the PTY closes first. Preserve terminal restoration, final
sentinel observation and crash precedence. Test with a separate-session
slave holder that outlasts the kill grace. Return by the grace plus poll
and scheduling tolerance, without waiting for or hunting that holder.

### Out of scope

No new command, agent hook, job inventory, automatic detachment, survival
guarantee, resume service or orphan cleanup. No change to recurring policy,
approval defaults, native Windows console observation, overnight queue
looping or the interrupted solarmonero campaign.

## Context

### Live design probes on Linux, 2026-12-22

I adapted the attached `poc_liveness_check.py` (its `Q` and top-level PTY
loop) in disposable scratch. The attachment remains the earlier word
probe. I used isolated Git directories, 120 columns by 40 rows, a 6 s
quiet trigger, the timing and final check above, and no Coga environment.
Claude Code 2.1.356 used Sonnet. Codex CLI 0.179.0 used `--no-daemon`
and workspace-write inside an isolated temporary home and /tmp. Several
setup attempts failed before conversation start, including a concurrent
sandbox mount failure. Timing below is from successful sessions.

| Agent and state | Sent | Reply | Time after Enter |
|---|---|---|---|
| Claude waiting on background `sleep 45` | MDYRVHNT | TNHVRYDM waiting on the background sleep to finish before touching DONE. | 1.26 s |
| Codex waiting at the prompt | RXKADSGP | PGSDAKXR Waiting for the next message. | 1.75 s |

Claude received the completion notification and ran `touch DONE` at
49.02 s from launch, after answering at 16.24 s. It also resumed on
the earlier wording. Codex's output after simple stripping read
`PGS esc to interruptDAKXR`. A second example for a regression fixture
uses challenge `BJVWRATD` and these PTY writes in order (ESC shown as
`\x1b`, irrelevant styling omitted).

```text
\x1b[22;1H• DTAR\x1b[40;18Hesc to interrupt\x1b[22;7HWVJB\x1b[22;12Hwaiting
```

The flat matcher missed this correct reply and retried Enter. Replaying
the writes at their row and column recovered `DTARWVJB waiting`.
The row matcher also caught two fresh live answers in about two seconds
before the final wording run. This evidence is why the design requires
more than ANSI removal.

For each agent I started `touch START && sleep 35 && touch END` and
triggered wrap-up six seconds after START. With `probe` as the ticket,
the agent was instructed to simulate the block and handoff in a reply
beginning WRAPPED. Time from Enter to WRAPPED was 7.20 s typed ahead
and 6.23 s after Esc for Claude, 3.35 s and 2.29 s respectively for
Codex. All four replied before END. Claude reported the typed-ahead
job in the background. Esc interrupted the turn on both. Codex could
still show a running terminal. This tests delivery, not persistence,
denial accuracy or process survival. Use a real fixture ticket for
the block and resume assertions. No production command ran in a probe.

Earlier Linux probes with Claude 2.1.355 and Codex 0.179.0 found that
Esc denied open permission requests. Codex left a question unsent with
a 1 s delay after Esc. Its open approval dialog continuously redrew so
silence alone never triggered a check. These were single trials.

### Expected handoff frequency

At `dcc1d222ef57406bb9547029f52210b7313573ef`, pair each
`[megalaunch] launched by megalaunch` in tracked live ticket events with
its following session record before another launch. Sum
`elapsed_seconds` by slug as a conservative proxy for one run, since
the records lack a queue run ID. Across 25 sessions on 13 tickets,
including seven implement plus peer-review pairs, 0/13 reached 50
minutes. The longest total was 1,594 s. Expect few budget blocks on
similar queue work. This small surviving sample cannot predict long
builds, other repositories or nightly campaigns. A 3 h wait would reach
wrap-up in its first hour. Repeated blocks need attended attention.

### Implementation map

- `src/coga/commands/launch.py`, `launch()` passes explicit options to
  `src/coga/launch.py`, `launch()`. In `src/coga/config.py`,
  `load_config()` rejects the former megalaunch table and calls
  `_parse_launch()`, which checks `_LAUNCH_LIMIT_KEYS` and distinguishes
  absence from disarm. `src/coga/session_limits.py`,
  `resolve_idle_timeout()` and `resolve_max_session()` resolve queue
  overrides using `_env_seconds()`. Rename these and their callers.
  Put shared parsing there and keep queue-specific decisions at the edge.
- In `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py`,
  `_run_megalaunch_from()` resolves limits beside the existing
  `QUEUE_IDLE_TIMEOUT_SECONDS` default. Pass run state through
  `_run_sweep()`, `_drain_satisfied_blockers()` and `_run_selection()`
  into `_launch_until_stop()` and `_launch_chain()`. The latter runs
  `run_script_phase()` before `spawn_agent_session()` and checks
  `_chain_stop_result()` before building the failure detail. Preserve
  exit failures and genuine cooperative blocks. A pre-existing blocked
  pick alone does not prove cooperation. `_finished_blocker_dependencies()`
  matches task refs in open asks, so test the exact resume reason against
  the drain. `_launch_until_stop()` owns checkout recovery and publishing.
- In `src/coga/repl_supervisor.py`, `run_with_done_marker()` proxies
  stdin through `_forward_input()`, feeds `OutputTail` and stops the
  process group through its nested `_trigger_term()`. Preserve
  `_sentinel_signals_done()`, `completion_pending()`, `_classify_exit()`
  and `ReplOutcome.done_signalled`. `deferred_done_marker()` marks every
  running Coga command pending, including nonterminal commands. The current
  loop reaches blocking wait only after PTY EOF. A measured 0.5 s cap took
  3.02 s with a separate `sleep 3` holding the slave. Keep reply tracking
  separate from the diagnostic tail. `src/coga/repl_supervisor_nt.py`,
  `run()` supervises a Job Object without a proxy.
- In `src/coga/launch.py`, `spawn_agent_session()` already knows the
  target, prompt, `_configured_secret_values()` and the user text excluded
  from usage. Supply the supervisor with the right wrap text and safe
  capture inputs. Carry elapsed time via `ReplOutcome` and
  `AgentSessionResult`. Send the sanitized timeout reason once through
  `src/coga/logfile.py`, `append_log()`, which routes live refs to
  `events.log`. Keep the existing `Agent timed out:` line in
  `_LaunchInvocation._supervise_steps()`. Pass its reason through
  `LaunchResult` too. `src/coga/usage.py`, `capture_session()` uses
  `_without_excluded_texts()` in transcript parsing and
  `_bounded_failure_output()` for diagnostic text. Reuse the normalization
  pattern from `src/coga/repl_supervisor.py`, `terminal_text()`.
- In `src/coga/recurring_runner.py`, `_launch_period()` calls the direct
  launch or `_run_delegated_task()`. Carry detail through
  `DelegatedRunResult` and the direct result into `_unfinished_reason()`,
  which currently substitutes elapsed time. Keep the fallback when missing.
  `_block_if_unfinished()` writes open asks and notifies the owner.
  `_task_outcome()` adds context before `_log_outcome()` applies
  `_one_line()` at 300 characters. Preserve existing status precedence.
  A delegated bootstrap done signal closes the parent as successful.
- `src/coga/commands/block.py`, `block()` requires `--task`, writes the
  ask via `src/coga/blackboard.py`, `append_blocker_text()`, and calls
  `src/coga/mark.py`, `mark_blocked()` before workflow exit and the
  scoped done signal. Verify a single open ask via
  `src/coga/blackboard.py`, `scan_blockers()`.
- Extend `tests/test_repl_supervisor.py`, `_run_through_pty_idle()`
  (rename it) with stand-ins and shortened timers. Preserve
  `test_done_signal_during_timeout_teardown_keeps_timeout()`. Exercise
  `tests/test_repl_supervisor_nt.py`, `test_fake_max_session_is_a_timeout()`
  under its new name. Add fake-clock chain and blocker cases beside
  `tests/test_megalaunch.py`, `test_megalaunch_drain_resolves_only_satisfied_blockers()`.
  Check reason propagation beside `tests/test_launch.py`,
  `test_direct_launch_timeout_exits_non_zero()` and
  `tests/test_recurring.py`, `test_sweep_records_delegated_timeout_as_timed_out()`.

### Documentation and related work

Under `src/coga/resources/templates/coga/bootstrap/contexts/coga/`,
update `launch/SKILL.md` (Options and exits, check and handoff protocol,
teardown and detach limits), `megalaunch/SKILL.md` (Sessions and budget),
`configuration/SKILL.md` (shared launch keys) and
`recurring/delegation/SKILL.md`. Update the package template
`src/coga/resources/templates/coga/coga.toml`, README and all remaining
rename hits, including `docs/contexts/coga-dev/internals/agent-spawn/SKILL.md`
and `docs/contexts/coga-dev/internals/activity-capture/SKILL.md`.
In `src/coga/resources/prompt-megalaunch.md` and
`src/coga/resources/prompt-queue.md` explain the reversed reply, timeout
and handoff with PIDs. Mention the default hour only in megalaunch.
Distinguish a requested handoff from a guaranteed one.

The sibling `decide-liveness-check-and-session-limit-for-recurr` owns
recurring policy. Coordinate with
`overnight/2-make-megalaunch-loop-until-no-approved-work-is-l` on its
three-failure estimate. Three quiet nonresponders cost about 51 minutes,
three continuously busy failures up to three hours of agent time at
defaults. Whichever change lands second should update the estimate.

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

### Teardown evidence (Linux, 2026-12-21)

Tested `src/coga/repl_supervisor.py`, `run_with_done_marker()`, with a short idle limit, Claude Code
2.1.354 and codex-cli 0.179.0 (`--no-daemon`), a probe stdio MCP server and a
job that logs who signals it.

| Case | Claude Code | Codex (its sandbox on) |
|---|---|---|
| MCP server's session | the agent's | the agent's (own process group) |
| Background command's session | its own | its own |
| Agent stopped by SIGTERM | job gets SIGTERM **from the agent**, dies before it exits | job dies, no signal logged |
| Agent frozen, then SIGKILLed | **job orphaned, still running** | job dies |
| Detach recipe | survives | dies when the command returns |

- In these runs the job was outside the agent process group. Treat its
  survival as uncertain.
- Detach recipe (tested under Claude and a Linux stand-in; it fails inside
  Codex's sandbox and is unverified on macOS and Windows). It prints the pid
  to record on the blackboard. Use a durable job and log location outside
  launch scratch. This starts a new job and cannot detach a running one.

  ```sh
  python3 -c 'import subprocess, sys; print(subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL, stdout=open(sys.argv[1], "ab"), stderr=subprocess.STDOUT, start_new_session=True).pid)' job.log COMMAND ARGS...
  ```

<!-- coga:blackboard -->

## Dev

pr: https://github.com/FastJVM/coga/pull/1408
branch: coga/idle-timeout-kills-an-agent-that-is-waiting-on-i
base: main
remote: origin
reviewed: c2a131278f62914ff92d9ffc4269975f73cb2f96

## Design handoff

The owner agreed to agent wall time, a 120 s grace, 600 s lead and keeping
Codex approval policy. The live tests above exposed status-bar redraws
inside a correct reply. Preserve the row fixture. Both wrap-up methods
reached both agents. Esc can interrupt work, but also clears an approval
dialog before typing. Count only reported denials. Actual blocking and
timeout propagation remain implementation tests.

Reconciled at `dcc1d222ef57406bb9547029f52210b7313573ef` with the packaged
ticket-enter rebase. Only the design and blackboard changed in this step.
The attached prototypes retain the earlier wording. Targeted validation,
composition checks and `git diff --check` passed. Native checks are deferred
to release.

## Evaluator review

Resolve the following before implementation. The body headings compose,
the frozen workflow matches `code/design-then-implement`, and the split
between queue accounting in the packaged ticket and shared supervision
in core fits one PR.

### Must fix, in priority order

1. **Protect the failure output too.** A safe timeout reason can still
   leave the same reply in stderr and Git. I fed `OutputTail` in
   `src/coga/repl_supervisor.py` a row containing `DTARWVJB testing ALPHA`,
   a write of `esc to interrupt` on another row, then `BRAVO.` back on the
   first row. With synthetic secret `ALPHABRAVO`,
   `src/coga/usage.py`'s `_bounded_failure_output()` retained
   `ALPHAesc to interruptBRAVO`. `capture_session()` prints that tail on
   timeout and `append_record()` logs it. Require a test that accepts the
   reply, then times out, and checks both sinks for fragments. Suppress
   unsafe reply output when it cannot be redacted reliably.
2. **Make the resume instructions work for each launch path.**
   `src/coga/launch.py`'s `_LaunchInvocation._classify_target()` refuses
   a blocked step with a script, even when an agent did the work after
   that script left the step open (see `tests/test_step_scripts.py`,
   `test_launch_enters_once_for_a_step_with_script_and_agent_phases`).
   It needs `coga unblock <slug> --answer ...` before launch, which can
   rerun the script. An owner assist needs `--agent <type>` again per
   `_refuse_human_handoff_launch()`. Specify and test those handoffs or
   narrow the plain-launch promise. Keep the ordinary blocked-agent case.
3. **Resolve conflicting completion instructions.** Under
   `src/coga/resources/`, `prompt-queue.md` tells a bootstrap agent that
   cannot proceed to signal done anyway. `src/coga/recurring_runner.py`'s
   `_run_delegated_task()` then closes the active parent successfully.
   `prompt-attended.md` only permits blocking on an explicit human request.
   Make the limit exceptions explicit in the selected conduct layer
   (`src/coga/compose.py`, `SESSION_CONDUCT_RESOURCES`). Check the composed
   attended and delegated instructions, including the liveness message's
   completion advice. Test that an unfinished delegate gives a report,
   withholds done and leaves the period timed out and blocked.
4. **Decide what bounds a pending command before Enter.** In
   `src/coga/repl_supervisor.py`, `deferred_done_marker()` covers even
   nonterminal commands. Today `run_with_done_marker()` still enforces
   silence while one is pending. A command stuck before the first check
   or between paste and Enter now suppresses submission forever. Grace
   never starts and `src/coga/recurring_runner.py`'s `_launch_period()`
   has no default hard cap. Explicitly accept and document that unbounded
   wait or specify a stop condition and reason without sending keys.
   Test both pending points with only the interval armed.

### Optional

- Spell out the short-limit expectation. With an 8 s cap, wrap starts
  at 4 s and Enter is due at 8.5 s. Assert the hard stop at 8 s and
  distinguish an attempted request from a submitted one.
- Keep the rename commit free of task state. If the separate review of
  `coga/tasks/blocks/README.md` calls for an edit, `coga/git` (Branch to
  merge) routes it through base publication.

### Evidence

Reproduced the Context sample at `dcc1d222e` (25 sessions, 13 tickets,
longest total 1,593.63 s). Reconciled with packaged ticket-enter at
`b11c08dedec17a9aa8298f4721b90944670f6edd`. Pop!_OS 24.04 LTS, Python
3.12.12, existing behavior only, 23 passed, 0 skipped, 0 failed, 3,282
deselected in 6.29 s. No live agent rerun. Native checks due at release.

```sh
TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -k 'blocked_interactive_resumes or human_handoff_without_agent or enters_once_for_a_step or selection_blocked_pick or drain_resolves_only or delegated_timeout or done_signal_during_timeout or fake_max_session or direct_launch_timeout or failure_output_redacts'
```

## Superseded designs

### 2026-12-21 — Separate 6-hour idle limit while background work is live

Superseded by: turn-end detection through Claude Code's `Stop` hook (see `## Description`).
Reason: the owner concluded no idle-timeout value works for autonomous agents; a second, longer limit is still a guess about silence. A same-day prototype showed the `Stop` hook reports background tasks and can nudge the agent, so the supervisor can react to turn ends instead of timing silence.

#### Description (as of 2026-12-21, design step)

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

#### Decisions (owner, 2026-12-21)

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


#### Acceptance criteria

Limits:

- A quiet agent with a live background job survives the ordinary idle limit
  and is stopped at the longer one, measured from last REPL activity.
- A quiet agent whose only descendants share its session (a stdio MCP
  server) is stopped at the ordinary limit.
- After the job ends, whether before or after the ordinary limit would have
  expired, a quiet agent gets one full ordinary idle interval, give or take one
  sampling interval.
- If the ordinary limit is larger than the longer one, the ordinary one
  wins. With the longer limit disarmed, a live job holds the session until
  max-session. Max-session still fires with a live job.
- Megalaunch and recurring resolve the longer limit as
  `COGA_REPL_BACKGROUND_IDLE_TIMEOUT` > `[launch].background_idle_timeout` >
  21600; zero or less disarms. The config key is shared-only, like its
  siblings. `coga launch --idle-timeout` uses 21600 and reads neither.

Report, on an idle or max-session stop with background work running:

- Each job is named with its pid as died or still alive, checked after the
  agent has exited.
- The text appears in the launch's `Agent timed out:` line, the megalaunch
  `failed` detail, the recurring blocker reason and outcome line, and the
  ticket's `events.log`. For a delegated recurring run it reaches the period
  ticket's `events.log`.
- Declared secret values are redacted from it.
- A liveness stop with no background work also writes its reason to
  `events.log`. A `done` or natural exit writes nothing new.

Docs and prompts:

- `coga/launch` states the teardown rule, the detach recipe and where the
  recipe does not work. Both queue conduct layers carry the short rule.
- A test runs the documented recipe and shows the work survives a
  supervisor teardown.
- On Linux, `python -m pytest` passes and `coga validate --json` reports no
  new errors (on 2026-12-21 it already reported two `broken-context` errors for
  other tickets). The recipe and the process listing are on the macOS release
  check.

#### Proposed shape

**1. Telling a job from a helper.** A job is a live (non-zombie) descendant of
the agent whose session id differs from the agent's. `pty.fork()` makes the
agent a session leader, so its session id is its pid. Both agents start tool
commands in a new session and keep MCP servers in their own (evidence in
`## Context`).

Add `src/coga/background_work.py`, used by the supervisor and by launch:

- `BackgroundProcess(pid, command, alive)`, a frozen dataclass.
- `running(agent_pid) -> list[BackgroundProcess]`: walk parent links from the
  agent, keep the processes in another session. On Linux read `/proc/<pid>/stat`
  and `cmdline`; elsewhere run `ps -A -o pid=,ppid=,stat=,command=` and call
  `os.getsid(pid)` on descendants (macOS `ps` does not print a usable session
  id). Skip a process that vanishes mid-read.
- `recheck(processes)`: the same list with `alive` set from a fresh listing,
  matching pid and command.
- `describe(processes, secrets) -> str`: name the leaves, which are the real
  work, plus any wrapper that survived. Redact with `text.redact_values`
  *before* truncating each command to 120 characters. Example:
  ``background work: `python3 grid.py` (pid 812) died; `gem5 run` (pid 815)
  still alive``.

**2. Supervisor** (`src/coga/repl_supervisor.py::run_with_done_marker`). Add
`background_idle_timeout: float | None`, defaulting to the 6-hour constant.

- While an idle limit is armed and the REPL is quiet, sample `running()` every
  `min(5, idle_timeout / 4)` seconds, and once more when the ordinary limit is
  about to fire. Sampling before expiry is what makes the full interval hold
  for a job that ends at, say, 800 s of 900. When a sample finds work, set
  `last_background = now`.
- Work live: stop when `now - last_activity >= max(idle_timeout,
  background_idle_timeout)`; never, if the longer limit is disarmed. The reason
  is `background-idle-timeout (no REPL activity for 21600s with background work
  running)`.
- No work: stop when `now - max(last_activity, last_background) >=
  idle_timeout`, with today's reason text.
- Before a `timeout` `_trigger_term`, keep the current list. After `waitpid`,
  poll `recheck` until all are gone or `_KILL_GRACE_SECONDS` passes. Put the
  result in a new `ReplOutcome.background` tuple. Signals do not change.

**3. Limits.** Add `BACKGROUND_IDLE_TIMEOUT_SECONDS = 21600.0` and
`resolve_background_idle_timeout(cfg)` to `src/coga/session_limits.py`. Add the
key to `config._LAUNCH_LIMIT_KEYS` and `config._parse_launch`, with a presence
flag as `idle_timeout` has. Thread the value beside `idle_timeout` from
`_run_megalaunch_from` and `recurring_runner._launch_period` down to
`launch.spawn_agent_session`. No new CLI flag.

**4. Carrying the report.**

- `launch.spawn_agent_session`: on a `timeout` outcome, build the text with
  `describe(outcome.background, usage_secret_values)`, return it as
  `AgentSessionResult.background_report`, and when `record_launch` is set call
  `append_log(cfg, ref.id_slug, actor, "session stopped: <reason>; <report>")`.
  This one write covers launch, megalaunch and ordinary recurring runs.
- `launch._supervise_steps` adds the report to its `Agent timed out:` line and
  returns reason plus report in a new `LaunchResult.detail`. `_prepare_target`
  passes a delegated run's detail through as well.
- Megalaunch's `_launch_chain` adds the report to the `failed` detail.
- `recurring_runner._run_delegated_task`: the shared write goes to the bootstrap
  ref's session log, so on `timeout` also append the detail to the period
  ticket, and return it in `DelegatedRunResult.detail`. `_launch_period` takes
  `detail` from both paths. `_unfinished_reason` becomes
  `timed out after Ns: <detail>`.

**5. Windows.** `run_with_done_marker` does not forward the new limit.
On a max-session stop the report is the fixed sentence `any background work
ended with the session (Windows does not list it)`; the kill-on-close Job makes
that true. No process enumeration.

**6. Docs and prompts.** Update the topics listed under "Docs to update". Put
the rule in a new `## Background work` section of `coga/launch`, covering:

- Ending a session ends its background work, on `coga bump` as well as on a
  limit. A job can survive if the agent had to be SIGKILLed.
- The recipe, which prints the pid to record on the blackboard:

  ```sh
  python3 -c 'import subprocess, sys; print(subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL, stdout=open(sys.argv[1], "ab"), stderr=subprocess.STDOUT, start_new_session=True).pid)' job.log COMMAND ARGS...
  ```

- Detached work is not a descendant. It neither extends the idle limit nor
  appears in the report, so do not sit waiting for it: record it and hand off.
- It does not work inside Codex's Linux sandbox or on Windows. Keep the job as
  a normal background command there; the longer limit protects it.

Add one bullet to `prompt-megalaunch.md` and `prompt-queue.md`: background work
ends with the session and extends the idle limit only while it runs; detach
only what must outlive the session, as `coga/launch` "Background work" shows,
and record its pid.

**7. Tests.** In `tests/test_repl_supervisor.py`, use a Python stand-in agent
that starts `sleep` with or without `start_new_session=True`, and sub-second
limits: each limit case above, a job that dies with the agent, a job that
survives, and the recipe. Test `describe` and the `ps` branch (on Linux too) in
`tests/test_background_work.py`. Cover resolution, config and reporting in the
existing config, megalaunch, recurring (which holds the resolver tests) and NT
supervisor tests.

Order: 1, 2 with tests, 3, 4, 5, 6.

#### Out of scope

- Keeping background work alive across teardown, resuming it, or killing a job
  that survives.
- Tracking detached or reparented processes.
- Adding idle detection or process listing on Windows, or a default
  max-session.
- Repairing the solarmonero campaign.


#### What the job rule misclassifies

- Counted as a job though it is not: a helper that starts its own session, such
  as a browser launched by an MCP server, or a dev server the agent left
  running. The cost is a wait of up to 6 hours, never lost work.
- Not counted: work with no local process (cloud jobs, in-process subagents) and
  detached or reparented processes. The ordinary limit applies.


#### Design handoff

Spec is in the ticket body; the experiments behind it are in `## Context`
("Teardown evidence"). No code was written. macOS behaviour and Codex without
its sandbox are untested.

#### Open Questions

Each has a default the spec already uses; the owner can overrule it in
`review-design`.

1. **Command lines in Git.** `events.log` is committed, and the report puts up
   to 120 characters of each job's command line in it. Declared secrets are
   redacted, but a credential typed directly into a command would not be.
   Default: include the command, since "`python3` (pid 812)" says little. The
   alternative is program name and pid only.
2. **Windows report.** Default: one fixed sentence saying background work ended
   with the session, without naming it. Naming it needs process enumeration and
   would be a sibling ticket. Is the sentence enough?
3. **Codex on Linux cannot detach** work from inside its sandbox. Default:
   document it and rely on the 6-hour limit. Work longer than that needs a
   raised limit, a Claude step, or a human to start it.

#### Evaluator review

**Needs revision before implementation.** The body sections compose correctly.
The frozen workflow matches `code/design-then-implement`. The shared supervisor,
limit resolution and packaged megalaunch caller fit one PR.

##### Must fix, in priority order

1. **Bound teardown independently of PTY closure.** In
   `src/coga/repl_supervisor.py::run_with_done_marker`, the loop waits for
   PTY EOF before `waitpid`. A new-session job can inherit the slave and keep
   the queue stuck after the agent exits. On Linux a Python agent starting
   `sleep 3` with `start_new_session=True` and a 0.5 s max-session returned
   at 3.02 s with inherited stdio, versus 0.50 s with all streams redirected.
   By then the survivor would be reported dead. Require observing agent exit
   during teardown even with the PTY open. Test a survivor holding the PTY
   beyond the recheck grace and assert bounded return and its live PID.
2. **Define safe command text for every destination.** The proposed `ps`
   invocation rendered a synthetic `testvalue\npart2` as `testvalue part2`
   on Linux. `src/coga/text.py::redact_values` only replaces exact strings.
   Raw Linux argv can also contain newlines that split the single-line
   reason parsed by `src/coga/blackboard.py::scan_blockers`.
   `recurring_runner._block_if_unfinished` also sends that reason to Slack.
   Prefer executable name and PID where argv cannot be safely redacted.
   Require one-line, control-safe text and tests for multiline secrets and
   secrets crossing the 120-character cut before publishing any command.
3. **Preserve every job in recurring outcomes.** In
   `src/coga/recurring_runner.py`, `_log_outcome` calls `_one_line` with a
   300-character cap. Two 120-character commands produced 438 characters
   with the blocker prefix and lost the second PID and status. Specify how
   timeout reports bypass that cap or narrow the outcome requirement.
   Test the actual outcome line on ordinary and delegated runs. Also scope
   the guarantee for late completion since `_task_outcome` replaces detail
   for done/canceled tickets and `_record_outcome` drops it on success.
4. **Keep the pre-stop tree.** `BackgroundProcess(pid, command, alive)`
   cannot distinguish dead wrappers from leaves after reparenting.
   Retain parent IDs or a leaf flag at capture, or report every process.
   Specify a fresh sample at both timeout decisions, including max-session
   with no idle polling (see `tests/test_repl_supervisor.py`,
   `test_max_session_terminates_output_producing_child`). Test a wrapper and
   child with different fates and a job ending just before the longer limit.
5. **Scope the platform promises.** Make per-job acceptance POSIX-only and
   test the fixed Windows sentence separately. Remove the claim that the
   longer idle limit protects Windows jobs. `src/coga/repl_supervisor_nt.py::run`
   ignores idle limits, as documented in `coga/launch` (“Options and exits”).

##### Recommendations

- Schedule sampling against the next deadline. The POSIX loop's 0.25 s
  select interval exceeds the proposed 0.125 s sample at 0.5 s idle.
  Test with an open silent pipe because `_run_through_pty_idle` uses
  always-readable `/dev/null`. Update `src/coga/commands/launch.py` flag help.
- The exact recipe under a Linux stand-in returned the job PID, reparented
  it to PID 1 and wrote a completion line after the 0.5 s idle teardown.
  Keep the agent-specific caveats and native release checks. This probe
  did not exercise a real agent, macOS or Windows.

### 2026-12-22 — Claude `Stop` hook with a nudge, idle-timeout dropped for Claude

Superseded by: a liveness check typed into the TTY after the idle limit, answered with `coga alive` (see `## Description`).
Reason: the hook was Claude-only and could not see a session frozen without a turn end (a permission prompt, `StopFailure`); fixing permission prompts meant imposing a permission mode on users. Probes on 2026-12-22 showed the typed check works for Claude and Codex, inside a permission dialog, and lets work resume. Prototype scripts for this design: `poc_run.py`, `poc_stop_hook.py`.

#### Description (as of 2026-12-21, hook design)

Unattended sessions (`coga megalaunch`, recurring jobs) treat a REPL with no
output as hung: the supervisor's idle-timeout tears it down after 900 s. No
fixed value works. Agents now start multi-hour jobs and wait for them, so a
quiet agent is often working, and a stuck one can look the same. On
2026-12-18 the timeout killed a 3-hour gem5 campaign mid-run (see Context,
"Observed").

Replace silence-guessing with the agent's own turn-end signal. At spawn, Coga
gives Claude Code a `Stop` hook. When a turn ends:

- the done sentinel was written: the session ends as `done`, as today;
- the hook's `background_tasks` list is non-empty: allow the stop and wait.
  Claude starts a new turn by itself when the job finishes;
- neither: block once with a nudge (bump, block or keep working). On the next
  such turn end, the supervisor stops the session with a new outcome
  ("stopped without releasing the session"), not exit 124.

Done means: under megalaunch and recurring, a Claude session waiting on its
own background job is never stopped for being quiet. A Claude session that
ends its turn without releasing the queue is nudged once and then stopped
with a clear reason that names the agent's last message. A frozen session is
caught by a default max-session cap. Tests cover each case, and the docs
state the new rule.

##### Decisions (owner, 2026-12-21)

- **No idle-timeout for hooked agents.** Megalaunch and recurring stop arming
  the idle-timeout by default for Claude. An idle-timeout set explicitly (env,
  `[launch]` config, `--idle-timeout`) still applies, as an opt-in.
- **Claude only in this ticket.** Codex keeps today's 900 s idle-timeout. Its
  hooks (`hooks` feature, stable in codex-cli 0.179) are a sibling ticket,
  to be filed when this one lands.
- **Unattended runs only.** Attended `coga launch` does not get the hook: an
  agent there ends its turn to talk to the human.
- **Default max-session of 24 h** for megalaunch and recurring. It catches an
  agent that never ends its turn, such as a hung API call or a stuck tool. It
  resolves like its siblings (env > `[launch]` config > default; zero or less
  disarms). Attended launch keeps no default.
- **Ending a session ends its background work.** Coga does not keep it alive.
  Work that must outlive the session is explicitly detached by the agent,
  with its pid recorded on the blackboard (recipe in Context, "Teardown
  evidence").
- **Fix it in the shared supervisor and spawn path**, so megalaunch and both
  recurring paths (ordinary and delegated) get it.

##### For the design step to settle

- **Nudge count.** One nudge per session, or reset after a turn that used
  tools? Default: one per session.
- **Hook shape.** Choose the hook command (a `coga` subcommand or a packaged
  script) and how it is injected (`--settings` JSON, probably a new
  `[agents.<name>]` key beside `session_id_flag`). Choose how it signals the
  supervisor: hooks inherit Claude's env, so `COGA_DONE_SENTINEL` and a new
  stop-request path can reach it.
- **Report on a stop.** Write the stop reason and the agent's last message to
  the launch output, the megalaunch `failed` detail, the recurring outcome or
  blocker, and the ticket's `events.log`. Decide whether to name background
  work that was running at a max-session stop, using Claude's
  `background_tasks` (command and description, no pid) or a process listing.
  The text-safety constraints in Context, "Carried over from the superseded
  design", apply to any agent-provided text.
- **Merging with user hooks.** Does a `--settings` hook merge with the user's
  and the project's own `Stop` hooks? Probe it, since a user's blocking hook
  could fight the nudge.
- **Windows.** Hooks are not POSIX-specific, so turn-end detection may work
  on native Windows, which has no idle-timeout today. Verify at release, and
  do not promise it until then.

##### Out of scope

- Codex turn-end detection (sibling ticket).
- Keeping background work alive across teardown, resuming it, or killing a
  job that survives.
- Changing attended `coga launch` defaults.
- Repairing the solarmonero campaign.

##### Prototype results (Linux, 2026-12-21)

Claude Code 2.1.355, `--model haiku`, interactive under a PTY. Hook passed per
session with `--settings '{"hooks":{"Stop":[...]}}'`; the user's settings were
not touched. Harness and hook are attached as `poc_run.py` and
`poc_stop_hook.py`. The agent's working directory must be inside a trusted
repo, because Claude refuses an untrusted folder, and the trust prompt defaults
to "No, exit".

- **Background job.** Claude started `sleep 40 && …` with
  `run_in_background` and ended its turn. `Stop` fired with
  `background_tasks: [{"id": …, "type": "shell", "status": "running",
  "description": …, "command": "sleep 40 && echo finished > out.txt"}]`, so
  the hook allowed the stop. About 42 s later Claude started a new turn by
  itself, ran `touch DONE`, and `Stop` fired again with `background_tasks: []`.
  The session ended `done` at 47 s.
- **Ended without releasing.** Claude replied "hello" and stopped. `Stop` had
  no job and no sentinel, so the hook returned `{"decision": "block",
  "reason": "<nudge>"}`. Claude continued (`stop_hook_active: true` on the
  next payload), replied "nothing to do" and stopped. The hook requested a
  stop, 4 s in.
- **`Stop` payload keys:** `background_tasks`, `context_window`, `cwd`,
  `effort`, `hook_event_name`, `last_assistant_message`, `model`,
  `permission_mode`, `prompt_id`, `scratchpad_dir`, `session_crons`,
  `session_id`, `stop_hook_active`, `transcript_path`.
- **Documented, not probed** (code.claude.com/docs/en/hooks):
  - `Stop` does not fire on a user interrupt, and API errors fire
    `StopFailure` instead.
  - After eight consecutive blocks, Claude overrides the next one
    (`CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`). The count resets when Claude calls a
    tool.
  - `--bare` skips hooks.
  - `session_crons` lists scheduled wake-ups. Treat a non-empty list like a
    running job.
- **Not tested:** merging with the user's or the project's own `Stop` hooks
  (neither defines one here), Codex, macOS, Windows.

##### dontAsk probe (2026-12-22)

`--permission-mode dontAsk` with nothing allowed: Bash was refused immediately with no dialog; the agent explained, the hook nudged, the session stopped at 5.3 s. It also refuses `coga`, `git` and test commands unless allow-listed, which is why imposing it was rejected.

##### CPU probe (2026-12-22)

An idle Claude used 0.01–0.09 s CPU per 10 s; a background `sleep 60` used 0 s while its two processes stayed visible in their own session. CPU alone cannot tell waiting from dead.

#### Evaluator review (cold, 2026-12-21)

**Verdict: ready for the design step once the two prompt-stall gaps (Must fix 1–2) are named.** The code facts in Context check out. The problem, the owner's decisions and the open questions are clear enough for an agent with no prior context. The done sentence is a usable seed for the acceptance checklist.

**Code facts verified**
- `SENTINEL_ENV = "COGA_DONE_SENTINEL"`, `_KILL_GRACE_SECONDS = 2.0` and the nested `_trigger_term` are in `repl_supervisor.py`.
- `resolve_idle_timeout(cfg, *, default)` and `resolve_max_session(cfg)` have no default, as the ticket says ("no caller arms an implicit wall-clock cap").
- `QUEUE_IDLE_TIMEOUT_SECONDS = 900.0` is in megalaunch `ticket.py`, which reads `termination_reason` through `getattr`.
- `_one_line(text, limit=300)` and `_log_outcome`, `_unfinished_reason` and `_run_delegated_task` are in `recurring_runner.py`.
- `[agents.claude]` has `name_flag`, `session_id_flag` and `discussion`, in both `coga/coga.toml` and the packaged template.

##### Must fix (priority order)

1. **Permission prompts and other stalls with no turn end.** `poc_run.py` presses Enter whenever it sees "trust", "Yes, I accept" or "Do you want to proceed". The real supervisor does not, and Coga passes no permission mode (no `--permission-mode` or allowedTools in `launch.py` or `repl_supervisor.py`). An unattended Claude stuck on a permission prompt ends no turn and fires no `Stop`. Today the 900 s idle-timeout catches it. Under the new design it holds the queue for 24 h. Name this case and make the design choose a response. Options: a `Notification` hook (`permission_prompt` / `idle_prompt`) that requests a stop, a long idle cap kept for Claude, or an accepted 24 h risk written down. The Prototype section should also say that the harness auto-answered prompts.
2. **`StopFailure`, and Claude exiting without `Stop`.** The ticket notes that API errors fire `StopFailure` instead of `Stop`, but no rule handles it. After an API error Claude sits idle at the prompt, so the session again waits for the 24 h cap. Add `StopFailure` to the turn-end table, either as an immediate stop with its own reason or as a nudge. Also say that a crash or natural exit keeps today's `natural` outcome.
3. **Race between the done sentinel and the hook.** The supervisor creates the sentinel path in a temp dir and has `completion_pending(sentinel_path)`. The hook's "done" test must use the same rule: session id written, or completion pending. A bare `exists` check like the POC's is not enough, or the hook could request a stop in the middle of a `coga bump`. Point at `_sentinel_signals_done` and `completion_pending`, and suggest putting the stop-request file in the same `coga-done-*` dir.
4. **Make "unattended" precise.** `recurring_runner` already uses `default=None if interactive`. Say whether interactive recurring gets the hook and the 24 h default, and whether the 24 h default also applies to Codex. As written ("for megalaunch and recurring") it does, while Codex keeps its 900 s idle. The idle default becomes agent-dependent, and the resolver path should say how.
5. **Treat only running tasks as waiting.** POC entries carry `status`. A finished task still listed should not hold the session.

##### Recommendations

- **Tests.** "Tests cover each case" needs a mechanism. Say they use a stand-in agent that runs the real hook script on canned `Stop` payloads, plus one live Claude run recorded as a manual check.
- **Hook command.** Prefer `sys.executable -m coga …` over relying on `coga` being on the hook's PATH.
- **Stop exit code.** Say which exit code and `termination_kind` the new stop uses. "Not exit 124" alone is open-ended.
- **Wording.** The done sentence says "releasing the queue"; the Decisions say "session". Use one term.
- **Windows.** State whether the hook is injected under `repl_supervisor_nt` at all. It would need to poll the stop-request path there too.
- **Block cap and user hooks.** The 8-block cap only matters if a user's or project's `Stop` hook also blocks. That is already listed for the merge probe, which is enough.
- **Size.** Context is 2339 of 6061 tokens (39%), just under the 40% flag; Description plus Context is 56%. If you trim:
  - drop the Codex column of the teardown table (Codex is out of scope here);
  - shorten "Observed" to two lines;
  - drop the `/proc` timing line, unless the design chooses a process listing.
- **Workflow and scope.** `code/design-then-implement` fits a cross-cutting supervisor change. Keep it as one ticket: the 24 h default is the safety net that makes dropping the idle-timeout acceptable, so it should not be split out.
- **Contexts.** Nothing missing. The design step's own context is in the frozen workflow, and the topics this ticket edits are rightly cited rather than attached. The Claude hooks doc URL is cited, which is enough.
- **Stale content.** Nothing in the composed sections contradicts the new direction. The carried-over PTY, text-safety and 300-char points still apply. The superseded design's `- [ ]` acceptance list sits in the blackboard and is not composed. Before launch, make sure no blocker scan or checklist tooling reads it.

### 2026-12-22 — Liveness check answered by `coga alive`, 24 h max-session for megalaunch and recurring

Superseded by: the TTY-read answer (a reversed random code), a 1 h megalaunch session limit with a wrap-up handoff, renamed terms, and recurring policy moved to `decide-liveness-check-and-session-limit-for-recurr` (see `## Description`).
Reason: a command answer is a tool call that can itself open a permission dialog, and reading the TTY was already proven. The owner chose a 1 h task cap with a graceful handoff, with long work going to human-attended launches, and asked for recurring to be decided separately.

#### Description (as of 2026-12-22, `coga alive` version)

Unattended sessions (`coga megalaunch`, recurring jobs) treat a REPL with no
output as hung: after the idle limit (900 s by default) the supervisor tears it
down with exit 124. No fixed value works. Agents now start multi-hour jobs and
wait for them, so a quiet agent is often working. On 2026-12-18 the timeout
killed a 3-hour gem5 campaign mid-run (see Context, "Observed").

Turn the idle limit into a question. When the REPL has been quiet for the idle
limit, the supervisor types a liveness check into the agent's TTY. The agent
answers by running `coga alive "<what I am doing or waiting on>"`. An answer
keeps the session going, and the next check comes one idle interval later. No
answer within a short grace period stops the session, as the idle limit does
today. The interval no longer has to predict how long work takes. Probes in
Context show that both Claude Code and Codex answer a typed check in prose,
that Esc safely cancels a permission dialog, and that Claude resumes waiting
on its job afterwards. No probe has yet had an agent answer by running a
command; the design step must show that with a live run for each agent.

Done means: under megalaunch and recurring, an agent waiting on its own
background job answers the checks and finishes its work. The gem5 case passes
with a stand-in agent. An agent that ended its turn without `coga bump`,
`mark` or `block` is reminded by the check. An agent that does not answer is
stopped, and the stop reason names the check and the last `coga alive`
answer, if any. A default max-session bounds an agent that answers forever.
Tests cover each case, and the docs state the rule.

##### Decisions (owner, 2026-12-21 and 2026-12-22)

- **Ask, don't guess.** The idle limit triggers a liveness check, not a
  teardown. The answer is a command, not "any output": the TUI echoes typed
  text and redraws, so output after the check proves nothing.
- **Check sequence.** Send Esc. It closes a permission dialog as a denial and
  is harmless at an empty prompt. Wait about 3 s, type the question, press
  Enter, and press Enter once more if no answer has arrived after about 8 s.
  The question text says what to run, so an agent needs no prior knowledge,
  and it says to run `coga bump`, `mark` or `block` if the work is finished.
- **Default max-session of 24 h** for megalaunch and recurring. It bounds an
  agent that always answers and one that never goes quiet. It resolves like
  its siblings (env > `[launch]` config > default; zero or less disarms).
  Attended launch keeps no default.
- **Shared supervisor.** The check lives in `run_with_done_marker`, so
  megalaunch, both recurring paths and `coga launch --idle-timeout` get it.
  Native Windows has no idle detection (the agent owns the console), so it is
  unchanged.
- **Ending a session ends its background work.** Coga does not keep it alive.
  Work that must outlive the session is explicitly detached by the agent,
  with its pid recorded on the blackboard (recipe in Context, "Teardown
  evidence").

##### For the design step to settle

- **Grace period** after the check: about 2 minutes, measured from the second
  Enter? An answer takes seconds.
- **`coga alive` channel.** Write into the sentinel's `coga-done-*` directory,
  scoped by session id like `emit_done_marker`, so a stray inherited env var
  cannot keep another session alive. Is it a CLI command, or a flag on an
  existing one? It must work wherever `coga bump` works today, including
  Codex with `--no-daemon`.
- **No check once done is pending.** Never type into a session whose done
  sentinel or `completion_pending` is set.
- **Codex approval dialogs.** A Codex dialog redraws continuously, so the
  REPL never goes quiet and no check fires. Today's idle-timeout cannot catch
  it either. Default: run unattended Codex with `-a never`, so a refused
  command returns to the model as an error. Decide where that flag lives.
- **Stop outcome and report.** Keep `termination_kind == "timeout"` and exit
  124, with a new reason such as `no answer to liveness check (quiet 900s;
  last alive 14:02: "waiting on gem5 grid")`. The report reaches the launch's
  `Agent timed out:` line, the megalaunch `failed` detail, the recurring
  outcome and blocker, and the ticket's `events.log`. For a delegated
  recurring run, that is the period ticket's log. The answers themselves:
  log each to `events.log`, or only the last one in the stop reason?
- **Attended `--idle-timeout`.** The same check types into a REPL a human may
  be using. Confirm that is acceptable, or keep attended launches on plain
  teardown.

##### Out of scope

- Keeping background work alive across teardown, resuming it, or killing a
  job that survives.
- Process listing of background work for the report: the agent's own
  `coga alive` text replaces it.
- Idle detection on native Windows.
- Repairing the solarmonero campaign.

## Implementation

Owner confirmed in attended implementation that pending Coga commands can
defer the first Enter indefinitely with only an interval. Submitted grace
and hard deadlines still run. Suppress diagnostic tails after a check
because interleaved redraws can split secrets. Use path-specific resume
instructions and withhold completion on unfinished bootstrap wrap-up.

Rename landed first as ca08382bb. Focused Linux runs exercised both PTY
reply shapes, grace and key races, separate slave and stubborn child,
real block on a fixture ticket, safe stderr and event output, budget
routes and direct/delegated timeouts. No new overnight estimate in the
current queue implementation. Native verification remains release-only.

Live Linux probe through run_with_done_marker on 9dcf67764, Claude Code
2.1.356 Sonnet in an isolated 120x40 scratch repo, background sleep 35,
10 s quiet trigger, one challenge answered at 29.07 s, then touch DONE
observed at 41.49 s. First attempt stopped at folder trust before start.
The successful trace uses CSI G between words, now a regression fixture.
The fixture replays the actual reply. No live Codex rerun.

Final-head live verification used the same setup in a fresh scratch Git
directory. The production supervisor submitted one challenge, accepted
the reply at 29.00 s and observed DONE at 41.25 s after the sleep completed.
This checks continuation, not survival under termination. No production
ticket, hook or agent approval policy was changed by the probe.

Review the new repl_checks.Watch and Reply, especially human keystrokes,
pending commands, status sanitization and the distinction between a typed
and a submitted check. QueueLimits in the packaged megalaunch ticket owns
the per-run clock. The blocks README edit stays on base publication.
For the overnight follow-up, three quiet nonresponders take about 51 min
and three continuously busy failures can consume 3 h of agent time.

## Peer review

Codex in a separate review session, same tool identity as implementation.
The packaged ticket-enter rebase onto 9a6a46171 preserved all three patches
(`git range-diff`). Reproduced and corrected a secret prefix exposed at
a period after a TUI spacing change and an incomplete status joined to later
output (c807304ba), false matches on backward repaints and missed matches
on partial erases (5c4fd2b3b), and draft loss on bracketed paste and
interleaved terminal reports (5f49c189c). The cursor verification and
commit ran with session approval outside the sandbox after a mount failure.
The handoff fixture now runs the dependency drain and reopens the same
blocked ticket through attended launch (71b1b9b0f). Fragmented DCS and
SOS payloads could supply a false answer when split after the introducer.
fb057fcc2 keeps them buffered until their terminator.

The first Linux suite started on 71b1b9b0f and finished during review
with 3349 passed, 27 skipped, 1 failed in 561.67 s. The late-sentinel
fixture exposed its signal on any nonblocking wait, including (0, 0).
Reproduced by forcing that return. c2a131278 makes the fixture wait for
the actual PID. The same forced poll now preserves natural exit 3 and
the final sentinel observation. The suite started at fb057fcc2 before
the fixture change passed (3355 passed, 27 skipped, 0 failed, 585.01 s).
Both intermediate runs used the same Linux environment and command as
the final run below. Only the run started after the last commit counts
as approval evidence.

Replayed both successful implementation PTY captures at six chunk sizes
each, including single bytes. Every replay matched and retained the wait
status. No new live agent run in review.

## PR

```yaml
title: Check quiet agents and cap megalaunch time per ticket
author: codex
author_evidence: "Codex authored three implementation commits. A separate Codex review session authored the corrections. Claude was the subject of a disposable PTY test."
head: c2a131278f62914ff92d9ffc4269975f73cb2f96
base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
depth: deep
rationale: "The change sends terminal input and can stop unattended work. Review draft handling, redaction and time accounting closely. Both sessions used Codex."
implementation: "Rename settings, check quiet agents with a reversed code and reserve handoff time within a per-ticket queue budget. Preserve timeout detail through launch and recurring."
deviations: "The owner accepted unbounded pending-command deferral before submission with no hard cap. Script steps need unblock first and owner assists need the explicit agent. A challenge clears the diagnostic tail to avoid leaking split secrets."
limitations: "A draft can defer injection. Esc can interrupt work and process survival is uncertain. Native Windows and macOS verification is due at release. Review replayed the implementation Claude traces. Live Codex evidence is from design."
files:
  README.md: "Explain when to choose attended work."
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: "Record pending-command deferral."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Use the new launch terminology."
  docs/contexts/coga-dev/internals/activity-capture/SKILL.md: "Explain why the tail disappears and how synthetic requests are excluded."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Document polling, reply tracking and elapsed time."
  src/coga/bump.py: "Use the new launch terminology."
  src/coga/cli.py: "Reject retired flags before parsing, respecting the argument separator."
  src/coga/commands/launch.py: "Expose the new options and Windows refusal."
  src/coga/config.py: "Parse shared limits and distinguish disarm from absence."
  src/coga/launch.py: "Compose the right handoff and propagate timing, diagnostics and usage exclusions."
  src/coga/mark.py: "Use the new launch terminology."
  src/coga/recurring_runner.py: "Keep the supervisor reason through both recurring paths."
  src/coga/repl_checks.py: "Recognize fragmented replies, track drafts and schedule one key per poll."
  src/coga/repl_supervisor.py: "Integrate checks and poll child exit independently of PTY closure."
  src/coga/repl_supervisor_nt.py: "Keep Windows hard limits and report agent time."
  src/coga/resources/prompt-attended.md: "Align session conduct with check and handoff instructions."
  src/coga/resources/prompt-megalaunch.md: "Align session conduct with check and handoff instructions."
  src/coga/resources/prompt-queue.md: "Align session conduct with check and handoff instructions."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Document shared policy and per-run overrides."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "Describe deadlines, handoff, recovery and process survival."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Explain cumulative budgets across steps and retries."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/delegation/SKILL.md: "Keep unfinished delegated periods open on timeout."
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py: "Share a per-run budget and classify handoffs and forced stops."
  src/coga/resources/templates/coga/coga.toml: "Show independent settings and defaults."
  src/coga/resources/templates/coga/recurring/resolve-conflicts/ticket.md: "Use the new launch terminology."
  src/coga/session_limits.py: "Resolve overrides and calculate handoff lead."
  tests/conftest.py: "Use the new launch terminology."
  tests/fixtures/authoring_cancellation.py: "Use the new launch terminology."
  tests/test_autofix_job.py: "Use the new launch terminology."
  tests/test_cli.py: "Check migration errors, Windows refusal and separator pass-through."
  tests/test_compose.py: "Pin the attended limit exception."
  tests/test_config.py: "Reject stale names and malformed task budgets."
  tests/test_done_marker_emission.py: "Use the new launch terminology."
  tests/test_format_bridge.py: "Use the new launch terminology."
  tests/test_launch.py: "Check event and stderr safety, explicit limits and resume paths."
  tests/test_launch_script.py: "Use the new launch terminology."
  tests/test_megalaunch.py: "Exercise budgets across routes, late prompts and cooperative block."
  tests/test_recurring.py: "Verify both timeout reasons on direct and delegated runs."
  tests/test_repl_checks.py: "Replay live terminal bytes and test timing races with a controlled clock."
  tests/test_repl_supervisor.py: "Exercise real PTYs, stubborn children, release races and redraws."
  tests/test_repl_supervisor_nt.py: "Verify native policy with the fake Windows process tree."
  tests/test_retire.py: "Use the new launch terminology."
  tests/test_usage.py: "Exclude an injected check from transcript counts."
review:
  reviewer: codex
  kind: self
  status: passed
  head: c2a131278f62914ff92d9ffc4269975f73cb2f96
  base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
  detail: "A separate Codex session inspected the full 43-file diff and the corrections, compared the rebased patches, reproduced terminal and redaction defects, and verified the fixes with regressions, trace replays, PTY stand-ins and the Linux suite. Same reviewer identity as implementation. No outstanding must-fix findings."
checks:
  - command: "TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q"
    status: passed
    head: c2a131278f62914ff92d9ffc4269975f73cb2f96
    base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
    detail: "Pop!_OS 24.04 LTS Linux, Python 3.12.12, 3355 passed, 27 skipped, 0 failed in 550.80 s. Native Windows, macOS and Python 3.11 floor verification deferred to release."
  - command: "TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json"
    status: passed
    head: c2a131278f62914ff92d9ffc4269975f73cb2f96
    base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
    detail: "Pop!_OS 24.04 LTS Linux, Python 3.12.12, 144 valid, 0 errors, 48 obsolete-key and 2 large-blackboard warnings in 1.27 s."
  - command: "git diff --check origin/main...HEAD && git diff --check"
    status: passed
    head: c2a131278f62914ff92d9ffc4269975f73cb2f96
    base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
    detail: "Branch and working tree passed whitespace checks."
  - command: "git grep -niE 'idle.timeout|max.session' -- . ':!docs/archive/**' ':!coga/tasks/**' ':!coga/log/**'"
    status: passed
    head: c2a131278f62914ff92d9ffc4269975f73cb2f96
    base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
    detail: "Only migration diagnostics, rejection code and migration tests matched. Live task README checked separately."
  - command: "PYTHONPATH=$PWD/src .venv/bin/python \"$TMPDIR/replay-review.py\""
    status: passed
    head: c2a131278f62914ff92d9ffc4269975f73cb2f96
    base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
    detail: "Linux, Python 3.12.12. Replayed both successful Claude background-wait PTY traces through Reply in chunks of 1, 3, 7, 111, 4096 bytes and whole. All 12 matched and retained the status. Disposable probes used only launch scratch."
  - command: "PYTHONPATH=$PWD/src .venv/bin/python \"$TMPDIR/busy-review.py\""
    status: passed
    head: c2a131278f62914ff92d9ffc4269975f73cb2f96
    base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
    detail: "Linux, Python 3.12.12. Busy PTY stand-in received one complete wrap-up with no retry. Exit 124 in 12.002 s under a 12 s cap."
  - command: "PYTHONPATH=$PWD/src .venv/bin/python \"$TMPDIR/grace-review.py\""
    status: passed
    head: c2a131278f62914ff92d9ffc4269975f73cb2f96
    base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
    detail: "Linux, Python 3.12.12. A child started redrawing after the first Enter. One retry at 8.018 s, no-answer timeout with exit 124 in 125.549 s including 1 s quiet, 4.510 s send and 120 s grace."
  - command: "PYTHONPATH=$PWD/src:$PWD/tests .venv/bin/python \"$TMPDIR/clock-review.py\""
    status: passed
    head: c2a131278f62914ff92d9ffc4269975f73cb2f96
    base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
    detail: "Linux, Python 3.12.12. Six simulated QueueLimits and Watch cases under continuous output verified wrap-up at 3000 s, earlier session or task caps, hard deadlines and no injection for late starts."
  - command: "PYTHONPATH=$PWD/src:$PWD/tests .venv/bin/python \"$TMPDIR/late-review.py\""
    status: passed
    head: c2a131278f62914ff92d9ffc4269975f73cb2f96
    base: 9a6a46171dffff40b9cf7eaa9d7e4847e4a8cc8c
    detail: "Linux, Python 3.12.12. Forced a waitpid poll returning (0, 0) before reaping. The test preserved natural exit 3 with the final done observation."
```
