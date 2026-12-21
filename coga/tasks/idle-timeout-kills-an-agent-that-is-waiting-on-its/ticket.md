---
title: Idle-timeout kills an agent that is waiting on its own background job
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
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
step: 3 (review-design)
agent: claude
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

### Acceptance criteria

Limits:

- [ ] A quiet agent with a live background job survives the ordinary idle limit
  and is stopped at the longer one, measured from last REPL activity.
- [ ] A quiet agent whose only descendants share its session (a stdio MCP
  server) is stopped at the ordinary limit.
- [ ] After the job ends, whether before or after the ordinary limit would have
  expired, a quiet agent gets one full ordinary idle interval, give or take one
  sampling interval.
- [ ] If the ordinary limit is larger than the longer one, the ordinary one
  wins. With the longer limit disarmed, a live job holds the session until
  max-session. Max-session still fires with a live job.
- [ ] Megalaunch and recurring resolve the longer limit as
  `COGA_REPL_BACKGROUND_IDLE_TIMEOUT` > `[launch].background_idle_timeout` >
  21600; zero or less disarms. The config key is shared-only, like its
  siblings. `coga launch --idle-timeout` uses 21600 and reads neither.

Report, on an idle or max-session stop with background work running:

- [ ] Each job is named with its pid as died or still alive, checked after the
  agent has exited.
- [ ] The text appears in the launch's `Agent timed out:` line, the megalaunch
  `failed` detail, the recurring blocker reason and outcome line, and the
  ticket's `events.log`. For a delegated recurring run it reaches the period
  ticket's `events.log`.
- [ ] Declared secret values are redacted from it.
- [ ] A liveness stop with no background work also writes its reason to
  `events.log`. A `done` or natural exit writes nothing new.

Docs and prompts:

- [ ] `coga/launch` states the teardown rule, the detach recipe and where the
  recipe does not work. Both queue conduct layers carry the short rule.
- [ ] A test runs the documented recipe and shows the work survives a
  supervisor teardown.
- [ ] On Linux, `python -m pytest` passes and `coga validate --json` reports no
  new errors (on 2026-12-21 it already reported two `broken-context` errors for
  other tickets). The recipe and the process listing are on the macOS release
  check.

### Proposed shape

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

### Out of scope

- Keeping background work alive across teardown, resuming it, or killing a job
  that survives.
- Tracking detached or reparented processes.
- Adding idle detection or process listing on Windows, or a default
  max-session.
- Repairing the solarmonero campaign.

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

### Teardown evidence (Linux, 2026-12-21)

Run through the real `run_with_done_marker` with a short idle limit, Claude Code
2.1.354 and codex-cli 0.179.0 (`--no-daemon`), a probe stdio MCP server and a
job that logs who signals it.

| Case | Claude Code | Codex (its sandbox on) |
|---|---|---|
| MCP server's session | the agent's | the agent's (own process group) |
| Background command's session | its own | its own |
| Agent stopped by SIGTERM | job gets SIGTERM **from the agent**, dies before it exits | job dies, no signal logged |
| Agent frozen, then SIGKILLed | **job orphaned, still running** | job dies |
| Detach recipe | survives | dies when the command returns |

- So `killpg` does not kill the job; the agent does. This is why the report must
  check after exit.
- Compare session ids, not process groups: Codex gives MCP servers and its
  `codex-code-mode-host` helper their own process group.
- Codex's Linux sandbox gives each command its own PID namespace, so nothing
  started in it can outlive it. Codex without the sandbox was not tested.
- Plain `nohup ... &` also survived under Claude, because Claude's shell already
  has its own session. Do not document it: that depends on the agent.
- A `/proc` scan of 481 processes took 11 ms and `ps` 23 ms.
- Not tested: macOS. The claim that `os.getsid` works there on other sessions'
  processes needs the release check.

### What the job rule misclassifies

- Counted as a job though it is not: a helper that starts its own session, such
  as a browser launched by an MCP server, or a dev server the agent left
  running. The cost is a wait of up to 6 hours, never lost work.
- Not counted: work with no local process (cloud jobs, in-process subagents) and
  detached or reparented processes. The ordinary limit applies.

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

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/idle-timeout-kills-an-agent-that-is-waiting-on-i
base: main
remote: origin

## Design handoff

Spec is in the ticket body; the experiments behind it are in `## Context`
("Teardown evidence"). No code was written. macOS behaviour and Codex without
its sandbox are untested.

## Open Questions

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

## Evaluator review

**Needs revision before implementation.** The body sections compose correctly.
The frozen workflow matches `code/design-then-implement`. The shared supervisor,
limit resolution and packaged megalaunch caller fit one PR.

### Must fix, in priority order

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

### Recommendations

- Schedule sampling against the next deadline. The POSIX loop's 0.25 s
  select interval exceeds the proposed 0.125 s sample at 0.5 s idle.
  Test with an open silent pipe because `_run_through_pty_idle` uses
  always-readable `/dev/null`. Update `src/coga/commands/launch.py` flag help.
- The exact recipe under a Linux stand-in returned the job PID, reparented
  it to PID 1 and wrote a completion line after the 0.5 s idle teardown.
  Keep the agent-specific caveats and native release checks. This probe
  did not exercise a real agent, macOS or Windows.
