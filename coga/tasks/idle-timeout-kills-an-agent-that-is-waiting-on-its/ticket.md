---
title: Megalaunch asks a quiet agent before stopping it, and caps a task at 1 h with a handoff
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
step: 3 (review-design)
agent: claude
contexts:
  - coga-dev/principles
---

## Description

`coga megalaunch` treats a REPL with no output as hung: after the idle limit
(900 s by default) the supervisor tears it down with exit 124. No fixed value
works. Agents now start long jobs and wait for them, so a quiet agent is
often working. On 2026-12-18 the timeout killed a 3-hour gem5 campaign
mid-run and left no handoff (see Context, "Observed").

Replace guessing from silence with asking, and give each megalaunch task a
bounded, graceful end:

1. **Liveness check.** When the REPL has been quiet for the liveness
   interval (900 s by default), the supervisor types a check into the
   agent's TTY. The check carries a random code, and the agent answers by
   replying with the code reversed, then a few words on what it is doing or
   waiting for. The supervisor reads the answer from the PTY output. An
   answer keeps the session going. No answer within a short grace period
   stops it.
2. **Task budget with wrap-up.** In one megalaunch run, a ticket gets at
   most 1 h of agent time in total, across all the steps megalaunch chains
   for it. Each step's session is limited to what remains of the budget.
   Shortly before the limit, the supervisor types a wrap-up request: write a
   handoff on the blackboard (what ran, what is still running with its pid,
   how to resume), detach any job that must keep running, then
   `coga block --reason "session limit: resume with coga launch <ticket>"`.
   At the limit, a session that has not released is stopped.

Work longer than an hour belongs in a human-attended launch: plain
`coga launch <ticket>`, which has no default session limit. Megalaunch hands
the work off blocked, and nothing is lost silently.

Done means: in megalaunch, a quiet agent that answers the check keeps
running, and Claude resumes waiting on its job after answering. An agent
that does not answer is stopped with a reason naming the check. When a
ticket's agent sessions in one megalaunch run approach 1 h in total, the
running session is asked to wrap up. If the agent follows the request, the
ticket ends `blocked` with a blackboard handoff naming `coga launch`. If it
does not, it is stopped at the limit with a reason naming the session
limit. The idle-timeout and max-session terms are renamed throughout:
`grep -rni "idle.timeout\|max.session"` outside `docs/archive` and ticket
files finds only the fail-loud messages. Tests cover each case, and the docs
state the rule.

### Decisions (owner, 2026-12-21 and 2026-12-22)

- **Ask, don't guess.** The quiet trigger sends a liveness check instead of
  tearing the session down. The answer is read from the TTY: the reversed
  random code proves a reply, because the supervisor's own typed text never
  contains it. There is no new command, so no tool call or permission
  dialog stands in the way of an answer.
- **Check sequence.** Send Esc. It closes a permission dialog as a denial
  and is harmless at an empty prompt. Wait about 3 s, type the check, press
  Enter, and press Enter once more if no answer arrives within about 8 s.
  The check also says: if your work is finished, run `coga bump`, `mark` or
  `block`.
- **Megalaunch task budget: 1 h of agent time per ticket per run**,
  cumulative across chained steps, with the wrap-up request before it runs
  out. It is a megalaunch default beside `QUEUE_IDLE_TIMEOUT_SECONDS`, not a
  `[launch]` default, so `coga launch` and recurring are unaffected. An
  explicit session limit (env or `[launch].session_limit`) caps each session
  as well, and the smaller of the two applies. The budget bounds an agent
  that keeps answering and one that never goes quiet. Longer work is for
  plain `coga launch`, and the wrap-up text and block reason say so;
  `megalaunch --pick` keeps the budget.
- **Wrap-up for every session limit.** The shared supervisor sends the
  wrap-up before any armed session limit, whether from megalaunch's budget,
  `coga launch --session-limit` or a configured limit. Recurring arms none by
  default; its implications (Slack, blockers) belong to the sibling ticket.
- **New terms.** "Idle timeout" becomes **liveness interval** (`--liveness-interval`,
  `COGA_REPL_LIVENESS_INTERVAL`, `[launch].liveness_interval`).
  "Max session" becomes **session limit** (`--session-limit`,
  `COGA_REPL_SESSION_LIMIT`, `[launch].session_limit`). Per
  `coga-dev/project-stage` ("Compatibility is migration-only"), the old
  spellings fail loud with a message naming the new ones. There are no
  aliases.
- **Megalaunch policy only.** The mechanism lives in the shared supervisor
  (`run_with_done_marker`), so every caller that arms a liveness interval
  gets the check, including recurring under its existing 900 s default and
  `coga launch --liveness-interval`. Recurring's defaults and policy belong
  to the sibling ticket `decide-liveness-check-and-session-limit-for-recurr`.
  Native Windows cannot type into the agent's console, so it gets neither
  the check nor the wrap-up. Megalaunch on Windows keeps no default budget,
  as today. An explicit session limit there remains a hard kill, and the
  docs say so.
- **Ending a session ends its background work.** Coga does not keep it
  alive. Work that must outlive the session is explicitly detached by the
  agent, with its pid recorded on the blackboard (recipe in Context,
  "Teardown evidence").

### For the design step to settle

- **Prove the answer path live.** Probes so far had each agent reply with a
  word ("pong" reversed), and both did. Re-run with the real check text and
  a random code for Claude and Codex. Match after stripping escape sequences
  and whitespace, because Codex's redraws split or duplicate words. Pick a
  code alphabet and length that make accidental matches negligible. The
  reversed code also means an agent that quotes the check cannot match.
- **Wrap-up mid-turn.** The wrap-up usually arrives while the agent is
  working, which the probes never tried. Decide whether it sends Esc, which
  interrupts the turn, or types ahead and relies on the TUI queuing the
  message. Probe both agents.
- **Budget accounting.** Which time counts (agent sessions only, or also
  `ticket.py` and workflow scripts), whether a step starts when less than the
  wrap-up lead remains, and the setting's name and resolution (env > config >
  1 h; zero or less disarms).
- **Expected block rate.** Long test suites or builds in implement steps may
  hit 1 h routinely. Estimate it. Repeated budget blocks go to a human, not a
  retry loop.
- **Clock rules.** Measure the next check from the accepted answer. Do not
  count the supervisor's own typed bytes as activity. Run the grace timer
  independently of output, so a redraw loop cannot defeat it. Human stdin
  still counts as activity.
- **Grace period** after the check (about 2 minutes?), and the wrap-up lead
  time before the limit (about 10 minutes?).
- **No typing once done is pending.** Never send a check or wrap-up when the
  done sentinel or `completion_pending` is set.
- **Codex approval dialogs.** A Codex dialog redraws continuously, so no
  check fires: the REPL never goes quiet. The budget bounds this to 1 h of
  wasted queue time. Decide, rather than defer, whether unattended Codex runs
  with `-a never`, and where that flag lives. The packaged `coga.toml` has no
  Codex `launch_args`, and the flag would override the user's own policy.
- **Denial loops.** After Esc denies a dialog, an agent may retry and be
  denied again at each check. Count denials in the stop reason.
- **Stop outcomes and report.** For no answer: keep `termination_kind ==
  "timeout"` and exit 124, with a reason like `no answer to liveness check
  (quiet 900s; last answer 14:02: "waiting on gem5 grid")`. A session killed
  at the limit after ignoring the wrap-up is `failed`, with a reason naming
  the session limit. A session that blocked during wrap-up is an ordinary
  `block`. The text reaches the launch's `Agent timed out:`
  line, the megalaunch `failed` detail and the ticket's `events.log`.
- **Megalaunch TTY.** A human watching megalaunch could be mid-typing when a
  check fires. Typing counts as activity, so this needs typing that never
  reaches Enter. Decide whether that needs handling.

### Out of scope

- Recurring defaults and policy (sibling ticket).
- Keeping background work alive across teardown, resuming it, or killing a
  job that survives.
- Process listing of background work.
- Idle detection on native Windows.
- Repairing the solarmonero campaign.

## Context

### Prototype results (Linux, 2026-12-22)

Claude Code 2.1.355 (haiku, sonnet) and codex-cli 0.179.0 (`--no-daemon`),
interactive under a PTY. After N s of PTY silence the probe sent Esc, the
question, then Enter, and asked for a word not in the question ("pong" spelled
backwards) so that echo could not pass for an answer. Attached as
`poc_liveness_check.py`, with the final timing: 3 s after Esc, plus one Enter
retry. The agent's working directory must be inside a trusted repo: Claude
refuses an untrusted folder, and its trust prompt defaults to "No, exit".

| Case | Result |
|---|---|
| Claude, idle at prompt | answered in about 3.7 s |
| Claude, permission dialog open (manual mode) | Esc cancelled it, the command did not run, answered in about 3.5 s |
| Claude, waiting on a background job (`sleep 45`, `run_in_background`); check at 21 s | answered at 24 s; the job ended and Claude woke by itself; `DONE` at 51 s. **Work resumed.** |
| Codex, idle at prompt | answered in about 4 s |
| Codex, 40 s foreground command | never quiet: longest output gap 3.4 s, so no check fires mid-turn |
| Codex, approval dialog open | **never quiet** (continuous redraw), so no check fired. A forced check: Esc chose "No", the command did not run, answered. Codex then asked again. |

- With only 1 s between Esc and the question, Codex left the question
  unsent in its composer after the dialog closed. 3 s worked.
- Claude's REPL was quiet for 25 s while waiting on its job, so the check
  fires in exactly that state. Claude prints a spinner during a turn, so a
  check cannot interrupt a working turn. An Esc mid-turn would interrupt it,
  and the agent would then see the question.
- One haiku run detached its own job (`(sleep …) & disown` inside a
  background command), so Claude was never told when it ended. That was a
  model slip, not a check failure; sonnet used `run_in_background` correctly.
- Evidence limits: each case was a single run, the harness answered Claude's
  trust prompt itself, the question text differed from the decided check, and
  "work resumed" was shown only for Claude. Not tested: macOS, and the token
  and context cost of many checks over a long job.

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

### Current code

- `src/coga/repl_supervisor.py::run_with_done_marker` owns the POSIX loop. It
  already relays stdin to the PTY master, so it can type the check.
  `last_activity` moves only on PTY output or stdin. The idle and max-session
  checks both call the nested `_trigger_term`: SIGTERM to the process group,
  then SIGKILL after `_KILL_GRACE_SECONDS`. The idle branch becomes "send
  the check, then wait for the answer or the grace period".
- The done channel is a sentinel file in a `coga-done-*` temp dir, exported as
  `COGA_DONE_SENTINEL` (`SENTINEL_ENV`). `emit_done_marker` writes the session
  id into it, and the loop checks it with `_sentinel_signals_done`;
  `completion_pending` covers a bump in progress. The supervisor must not
  type a check or wrap-up once either is set.
- `ReplOutcome` carries `termination_kind` and `reason`. Timeout text is
  printed in `launch.py` (the `termination_kind == "timeout"` branch).
  Megalaunch builds its `failed` detail from `termination_reason` in
  `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py`.
  Recurring reports through `src/coga/recurring_runner.py`
  (`_unfinished_reason`, `_log_outcome`, `_run_delegated_task`).
- **Rename surface** (land it as its own first commit). `session_limits.py` reads `COGA_REPL_IDLE_TIMEOUT`
  and `COGA_REPL_MAX_SESSION`. `config._LAUNCH_LIMIT_KEYS` holds
  `idle_timeout` and `max_session`. `commands/launch.py` defines
  `--idle-timeout` and `--max-session`. The terms also appear in
  `launch.py`, `bump.py`, `mark.py`, `recurring_runner.py`, both supervisors,
  megalaunch `ticket.py` (including its module docstring), the packaged
  `coga.toml`, `README.md`, the topics
  under "Docs to update", and about 15 test modules. Run
  `grep -rn -i "idle.timeout\|max.session"` for the full list, excluding
  `docs/archive`.
- Limits resolve in `src/coga/session_limits.py` as env > config > caller
  default: `resolve_idle_timeout(cfg, default=…)`, and `resolve_max_session(cfg)`,
  which has no default today. Megalaunch's idle default is
  `QUEUE_IDLE_TIMEOUT_SECONDS` (900 s), and recurring passes
  `default=None if interactive`. "Zero or less disarms."
- `[agents.codex]` in `coga/coga.toml` sets `launch_args = "--no-daemon"`, so
  `COGA_*` variables reach Codex's shell commands. A Codex approval flag for
  unattended runs would sit beside it or in the spawn path.
- `src/coga/repl_supervisor_nt.py` is the Windows supervisor: a kill-on-close
  Job Object, and no idle detection.
- Tests: `tests/test_repl_supervisor.py` (a stand-in agent can read the check
  from its stdin and reply with the reversed code, or stay silent),
  `tests/test_repl_supervisor_nt.py`, `tests/test_megalaunch.py`, and the
  recurring runner tests.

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

- So `killpg` does not kill the job; the agent does. Any report of what was
  running must check after the agent has exited.
- Detach recipe (tested under Claude and a Linux stand-in; it fails inside
  Codex's sandbox and is unverified on macOS and Windows). It prints the pid
  to record on the blackboard:

  ```sh
  python3 -c 'import subprocess, sys; print(subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL, stdout=open(sys.argv[1], "ab"), stderr=subprocess.STDOUT, start_new_session=True).pid)' job.log COMMAND ARGS...
  ```

  Detached work is not the agent's to wait on: record it and hand off.
- Compare session ids, not process groups: Codex gives MCP servers and its
  `codex-code-mode-host` helper their own process group.
- Codex's Linux sandbox gives each command its own PID namespace, so nothing
  started in it can outlive it. Codex without the sandbox was not tested.
- Plain `nohup ... &` also survived under Claude, because Claude's shell already
  has its own session. Do not document it: that depends on the agent.


### Carried over from earlier designs

The Codex evaluator's review of the first design (2026-12-21, archived) raised
points that still apply:

- **Teardown can stall on the PTY.** The loop waits for PTY EOF before
  `waitpid`. A new-session job that inherited the slave keeps the PTY open
  after the agent exits. Measured: a 0.5 s max-session returned at 3.02 s
  while a `sleep 3` held the PTY. A stop must observe the agent's exit while
  the PTY is still open, and return in bounded time.
- **Agent-provided text is unsafe as is.** The answer text captured from the
  TTY goes into
  `events.log` (committed), Slack (recurring blocker reason) and one-line
  reasons parsed by `blackboard.scan_blockers`. `text.redact_values`
  replaces exact strings only. Make the text one-line and
  control-character-free, redact declared secrets before truncating, and test
  a secret that crosses the cut.
- **Recurring outcome lines are capped.** `recurring_runner._log_outcome`
  calls `_one_line` with a 300-character cap. Size the stop reason to fit.

### Related work

- `overnight/2-make-megalaunch-loop-until-no-approved-work-is-l` edits the same
  megalaunch code and estimates about 45 minutes for three consecutive idle
  failures. Under this design a frozen session can hold the queue until the
  1 h session limit, so whichever ticket lands second must correct that
  estimate.
- `coga-dev/testing/verification`
  (`docs/contexts/coga-dev/testing/verification/SKILL.md`) is cited, not
  attached: per-change checks run on Linux, and macOS and Windows are checked
  at release.
- Sibling: `decide-liveness-check-and-session-limit-for-recurr` decides
  recurring's liveness interval, session limit and attended stance.
- Earlier designs (a 6-hour second idle limit; a Claude `Stop` hook; a
  `coga alive` answer command) are
  archived on the blackboard under `## Superseded designs`.

### Docs to update in the same PR

These topics are cited, not attached, because this ticket edits them. Paths are
under `src/coga/resources/templates/coga/bootstrap/contexts/coga/` unless given
in full.

- `coga/launch` (`launch/SKILL.md`, "Options and exits"): owns the
  `--idle-timeout` / `--max-session` contract. Rename both flags and add the liveness check,
  the session limit with wrap-up, and the teardown and detach guidance.
- `coga/megalaunch` (`megalaunch/SKILL.md`, "Sessions"): it says idle and
  max-session backstops are armed with recurring's resolution. Update that
  and link to the rule.
- `coga/configuration` (`configuration/SKILL.md`, the `[launch]` row) and the
  packaged `coga.toml` template, for the renamed `[launch]` keys and any
  Codex approval setting. The 1 h budget is a megalaunch default, not a
  `[launch]` one.
- `coga-dev/internals/agent-spawn`
  (`docs/contexts/coga-dev/internals/agent-spawn/SKILL.md`): outcome kinds,
  `reason`, and native Windows.
- `prompt-megalaunch.md` and `prompt-queue.md` under `src/coga/resources/`:
  one line each. Answer a Coga liveness check as it asks (the reversed
  code); no answer stops the session. A megalaunch task gets 1 h, then a
  wrap-up request. Background work ends with the session, so
  detach only what must outlive it and record its pid.

- `README.md`, and every other file in the rename surface above.

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/idle-timeout-kills-an-agent-that-is-waiting-on-i
base: main
remote: origin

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
