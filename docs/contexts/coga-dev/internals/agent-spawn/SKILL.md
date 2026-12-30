---
name: coga-dev/internals/agent-spawn
description: The `coga.launch` Python API and its internal phases, and the single shared agent-spawn path (`spawn_agent_session`) — its compose/prompt-file/argv/audit/spawn/teardown order, per-caller parameters, large-prompt file delivery, the PTY supervisor's done sentinel and exit classification, the unsignalled-advance advisory, and the missing-file versus missing-CLI split.
---

# Shared agent spawn

Every command that starts an agent goes through
`src/coga/launch.py` `spawn_agent_session`: "spawn one agent once".
Callers are `coga launch`'s step supervisor, megalaunch, recurring
delegation, and `coga ticket` authoring. Do not hand-roll compose→spawn in a
new command; add the difference as a parameter. A forked copy once lost the
PTY watcher and REPLs stopped releasing on the sentinel.

## Launch API and phases

The CLI adapter (`src/coga/commands/launch.py`) owns Typer arguments,
presentation and process exits. Python callers use `coga.launch`: ordinary
parameter defaults, `LaunchResult(kind, exit_code)` for a completed launch,
and `LaunchBail(code, reason)` for a refusal or propagated failure.
`LaunchBail` is an ordinary exception, never `SystemExit`. Progress goes
through the scoped `launch_reporting` callback (plain stdout/stderr by
default); callers can render it independently of the result. Delegation
retains the actual session exit code. Signals unwind library handlers before that
public boundary translates them into `LaunchBail`; recoverable exception
handlers must not swallow termination. Internal callers must not invoke the
Typer command function.

`_launch` coordinates one `_LaunchInvocation` through five fixed phases:
`_prepare_target` (resolve and admit the target, including a delegated
recurring period), `_classify_target`, `_run_initial_script`,
`_prepare_agent`, and `_supervise_steps`. Each phase can return a completed
result before the next begins. Mutable config, target, routing and blocker
state belong to that invocation. After target admission `_launch` opens one
`run_state.launch_tmp_scope` that covers the script phase and the whole
supervised step chain; a prompt report executes nothing and opens none, and
`--read-only` dispatch opens its own scope with `sweep=False`. The scratch directory layout and cleanup rules are documented in
[coga/launch](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md#run-state).
This is internal organization, not a phase registry or extension surface;
the ordering guarantees in [coga/launch](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md) apply across
those boundaries. `prepare_agent_launch` is the shared readiness operation
for ordinary launch and megalaunch. It resolves the agent and CLI, validates
prompt layers, builds the scoped environment, and checks command
representability. It returns `PreparedAgentLaunch` (agent, rendered prompt or
resolved layers, environment, CLI path) or a typed `AgentPreparationError`;
it writes no repo state, though secret resolution may call an external
provider. Callers keep their own admission and lifecycle writes. Ordinary
launch renders its prompt from the final prospective ticket using the
resolved layers while their selection still matches. Megalaunch retains its
readiness prompt and passes `build_supervised_step_env` as the
`env_transform`, so the command check and the returned environment are the
supervised step mapping it spawns with. The `--agent` continuation rule is
the `consecutive_agent_override` flag in `_supervise_steps`.

Before composing an agent step, `_prepare_agent` checks the selected CLI,
runs the workflow's enter script when declared, and reloads the config and
ticket after entry. It then prepares the agent and writes any pending launch
preparation (`_commit_launch_preparation`). The packaged branch workflows use their enter script to select
the ticket branch and their exit script to publish ticket state.
[Git step scripts](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md#branch-step-scripts)

The same public `launch(..., read_only=True)` selects the stateless script
policy owned by [launch](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md#read-only-command-dispatch),
before ordinary invocation setup. It uses `run_script_phase` with an
explicit effect policy, not a second subprocess implementation.

Ordinary launch selects discussion delivery for `bootstrap/orient`. Guided
ticket authoring uses `bootstrap/ticket/ticket.py` to start a discussion session
with its own interview kickoff.

## Order inside one call

1. `apply_task_env` rewrites `COGA_TASK_*` and clears inherited assist state.
   When the operator is human and explicitly passes `--agent`, launch sets
   `COGA_ASSIST_AGENT` for that step without recording an assist on the ticket
   ([human assist](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/human-assist/SKILL.md)).
2. Compose the prompt, or use a caller's preflighted `composed_prompt`
   bytes (megalaunch), then append `prompt_suffix` (launch arguments only).
3. Write the prompt file; build argv with `build_agent_command`.
4. Run the optional `validate_before_spawn` guard, append the launch audit
   when `record_launch` is set, update the terminal title, and run the optional
   `before_spawn` callback.
5. Call `repl_supervisor.run_with_done_marker`.
6. In teardown, call `usage_tracking.capture_session` if the child started
   and clean up the prompt file.

The step chain (per-step operator and CLI re-resolution, claude↔codex
rotation, `COGA_SUPERVISED`, respawn) wraps this call and stays launch-only.
`build_supervised_step_env` pins `COGA_SUPERVISED=1`, `COGA_EXPECTED_TASK`
(absolute task path), and `COGA_EXPECTED_STEP` per step; the spawn never
reassigns that pair, so it keeps naming the outer session for `coga bump`'s
stale-session guard and the other lifecycle commands that scope their
authority to it: `task_env.apply_task_env` calls `clear_task_env`, never
`clear_launch_env`. Megalaunch mints the same pair. Both also pin
`COGA_EXPECTED_AGENT`, the agent nickname actually spawned (an `--agent`
override included), so `bump` and `mark done` from that session credit
`agent:<who ran>` rather than the step's routed operator. Known gap
(unresolved, no follow-up ticket): `coga slack` does not read it.
`bootstrap/slack/ticket.py` builds its actor from `current_operator`, the routed or
default agent, so under an override (seen with `coga dream --agent codex`,
2026-09-24) it logs `[agent:claude]` and posts "claude on <slug>"; an
agent-run `coga create` in the same runs logged `[human:<user>]`, because its
actor comes from `created_by`. Before spawning the agent, `_supervise_steps` calls
`run_state.apply_tmp_env` with the launch scope. The same helper redirects
temp variables for scripts, megalaunch children and guided ticket
interviews. It also clears inherited
`COGA_DATA_DIR` and `COGA_TASK_DATA_DIR`. [Run state](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md#run-state)
Secrets are minted per step from the freshly read config and ticket.

## Per-caller parameters

- `env`: launch passes `build_launch_env`; authoring passes the ambient
  environment scrubbed of 1Password CLI auth (`config.scrub_op_auth_env`),
  with no Coga secrets (`secrets_are_scoped=False` keeps usage
  redaction from matching unrelated variables).
- `discussion`: for orientation and guided ticket interviews, the prompt
  goes through the agent's `discussion = "...{prompt}..."` template, else the
  built-in `claude` (`--append-system-prompt`) or `codex`
  (`-c developer_instructions=`) template. It lands as context, so the
  human's first ask names the session; `name_flag` is skipped. An agent with
  no template gets the ordinary argv below, with the prompt as first message.
- `kickoff`: the first user turn (`coga ticket`'s greet-first token).
  `_agent_command_parts` alone positions it, for POSIX and Windows. After a
  discussion template it is a separate `[prompt_flag] <kickoff>`. Without one
  it joins the end of the prompt, because a CLI cannot be assumed to accept
  two messages. No separator is added: the prompt ends with the launch marker
  and a newline, and a pointer with its own separator (U+2028 for a batch
  agent), so the kickoff gets its own line and a batch pointer gains no raw
  line break.
- `include_blocker_preamble=False` and `stateless_identity` for authoring.
- `launch_context` selects the one session-conduct layer
  (`coga/prompt-composition`).
- `delegated_run_owner`: recurring delegation only, through
  `launch_with_before_spawn`; the run's owner (`""` when it has none), for
  [usage attribution](../activity-capture/SKILL.md#user-attribution).

Otherwise argv is
`<cli> [launch_args...] [name_flag title] [session_id_flag uuid] [prompt_flag] <prompt>`.
The agent's `launch_args` tokens (`shlex`-split, empty by default) also follow
`<cli>` in the discussion shape, so every interactive spawn carries them
([agent config](../agent-config/SKILL.md)).
Codex's interactive TUI attaches by default to a shared `codex app-server`
daemon (observed in codex-cli 0.162.x) that spawns shell commands with its own
environment, so the `COGA_*` variables above never reach them; the shipped
`coga.toml` therefore sets `launch_args = "--no-daemon"` for codex. Core adds
no built-in default. Codex rejects the flag only with `--remote` and the
`agents`, `queue`, and `remote-control` subcommands, none of which Coga uses.

## Large prompts

Oversized prompts use file-pointer delivery; the POSIX threshold and
prompt-file lifetime are owned by [compose](../compose/SKILL.md#delivery).

Native Windows budgets the complete serialized command, not one argument.
`launch._plan_windows_agent_command` builds the final role-tagged argv
(`launch._agent_command_parts`: launch options, discussion tokens, title,
session ID, prompt flag, kickoff) and hands it to `repl_supervisor_nt.plan_agent_command`.
That resolves the CLI against the child environment's PATH/PATHEXT and keeps
the full prompt only if both the agent line (`subprocess.list2cmdline`) and
the interactive wrapper line fit 32,767 UTF-16 units including NUL. Fixed-width
placeholder Job/gate names make the preflight measurement equal the spawn's,
and the supervisor checks the real lines again. Otherwise it rebuilds with the
pointer and checks again.

A `.cmd`/`.bat` CLI always gets the pointer, joined with U+2028 instead of
CR/LF, and the lossless batch transport. `batch_quote` always quotes each
token, doubling embedded quotes and only the backslash runs before a quote.
The full line goes into a fresh `COGA_BATCH_<uuid>` child variable, and the
wrapper runs the system `cmd.exe /d /e:on /v:off /s /c "%COGA_BATCH_<uuid>%"`
as a raw command line. One expansion means percent sequences in values stay
literal. The literal and expanded shell lines are bounded at 8,191, the value
at 32,767. Raw CR/LF in any other batch argument refuses by role. The
transport is lossless only up to the shim: it cannot repair a shim that
re-parses its own path. npm's cmd-shim does `SET dp0=%~dp0` unquoted, so an
install directory containing `&` or `^` breaks it (`?\ was unexpected at this
time`), as does a shim that embeds its literal directory in batch source. Treat
such a failure as a shim limit, not a transport bug;
`tests/test_repl_supervisor_nt.py`'s npm-shaped directory omits only those two
characters for this reason.

`launch.agent_command_refusal` plans the pointer form at the callers'
preflight: launch's `_prepare_agent` before lifecycle writes, `coga ticket`
before a new ticket, and megalaunch before starting the ticket. Megalaunch's check
plans against the supervised step environment it spawns with (via
`prepare_agent_launch(env_transform=...)`). Ordinary launch's check plans
against the plain launch environment, before the per-step supervised
variables and tmp redirection are applied; the planner reads only
PATH/PATHEXT, which neither addition changes. An unrepresentable
command exits 2 in `coga launch` and `coga ticket`, or fails only that ticket
in megalaunch. The spawn-time plan refuses the same
way before audit or admission (`AgentCommandRefused`, a `ComposeError`).

## The supervisor

On POSIX the child runs in a PTY with proxied stdio (plain `subprocess.run`
when stdout is not a TTY). On native Windows `run_with_done_marker` validates
its arguments and then delegates to `repl_supervisor_nt.run`, described
[below](#windows-supervisor). PTY output is never a completion channel. `coga bump`,
`coga mark done`, `coga mark canceled`, and `coga block` call
`emit_done_marker`, which atomically writes the task's `id_slug` to
`$COGA_DONE_SENTINEL`; the supervisor polls every 0.25 s and accepts a content
match (slug, not path, so a bump from another checkout works). Under
`cli.main`, `repl_supervisor.deferred_done_marker` holds that write until the
command returns and leaves
`<sentinel>.pending-<pid>` for the command's lifetime; both supervisors skip
the terminal-status probe while `completion_pending` finds a live one, and
`remove_sentinel_dir` clears the private directory. Ticket spawns
also supply `launch._terminal_status_probe` through the supervisor's
`terminal_status` callback. The polling and signal handling live in
`src/coga/repl_supervisor.py`.
Both completion paths send SIGTERM then SIGKILL after 2 s.

The POSIX select loop drives `repl_checks.Watch` one key at a time after
ready IO and completion checks. `Text` decides which output is activity: a
letter or digit outside terminal escapes, so symbol-only animation stays
quiet without a screen model or an agent name. `Reply` tracks a rolling stream and bounded
cursor rows separately from diagnostics. It buffers incomplete terminal
escapes across reads so control strings cannot supply a reply.
Moving back to overwrite a code
breaks the stream match. Partial erases keep unaffected cells available
for a row match. A line break before the status
period drops the text without undoing a match or a reported denial.
The watcher checks secret prefixes at that period even when the terminal
changed the spacing. The loop polls `waitpid(WNOHANG)`
through teardown even after EOF. `ReplOutcome.elapsed_seconds` carries
monotonic spawn-to-exit time through `AgentSessionResult` to the queue.

Until a liveness challenge is typed the POSIX PTY loop feeds child output to the caller's
`OutputTail` (`output_tail=`), a 16 KiB raw rolling buffer. Its `text()`
strips ANSI sequences and control characters and normalizes line endings
(`terminal_text`).
`spawn_agent_session` owns the instance, so the tail survives a supervisor
exception. It passes the text and whether the buffer rolled over to
[activity-capture](../activity-capture/SKILL.md#record-schema-usage_schema--2).
The non-TTY fallback and the Windows supervisor leave the child on inherited
stdio and feed nothing. If the master rejects late keystrokes with EIO,
the loop drops them and ends through the PTY's EOF and `waitpid`.
Other input write errors propagate as supervisor failures.

`ReplOutcome.kind`: `natural` (own exit, own code), `done` (0, with sentinel
or terminal-ticket trigger in `reason`), `timeout`
(124, liveness or session limit with the exact trigger in `reason`), or `crash`
(`128 + signal` for any signal Coga did not send). `kind` is the *teardown
cause*: `timeout` means a liveness limit started the teardown, not proof
that no done signal ever arrived. How this maps to an activity record's
`outcome_status` is owned by
[activity-capture](../activity-capture/SKILL.md#record-schema-usage_schema--2).

`ReplOutcome.done_signalled`, carried to callers as
`AgentSessionResult.done_signalled`, is a separate observation. It is set
when a matching sentinel is seen while polling, during a teardown already
under way, or in one final check after the child exits and before the
sentinel is deleted (cleanup runs on every path). It never feeds exit
classification, so a done signal followed by a real crash stays a `crash`
with `done_signalled` true. The non-TTY path has no sentinel channel and
reports false (no observation). The POSIX PTY child records a failed
`exec` in its private session directory. The supervisor reads and removes
the record after the child exits. It passes `exec_failed` through
`ReplOutcome` and `AgentSessionResult` so megalaunch can report the failed start.
Launch samples `(status, step)` in its final spawn callback. Megalaunch
records the pair before calling `spawn_agent_session`. They compare it with post-session state through
`repl_supervisor.unsignalled_advance_warning` to print the
[advisory](#unsignalled-advance-advisory) below.

Both supervisors send terminal reset sequences only after a Coga-initiated
stop. When a POSIX child exits normally after the stop, Coga enters the
alternate screen before leaving it. This saves the cursor below any exit
banner. A second bare leave can move tmux's cursor back over the banner.
If a signal kills the child, Coga only leaves the alternate screen.
Entering it again in Vim's terminal can overwrite the saved shell cursor.
Exit status only approximates whether the child restored the screen.
Windows always uses the enter/leave pair.

A stateless bootstrap target has no
lifecycle: `coga mark done bootstrap/<name>` is its completion signal,
attributed to its explicit agent or the configured default; an invalid
explicit agent refuses before any audit line. Its roll-up `coga slack` FYI
is not terminal.

### Windows supervisor

The agent inherits the supervisor's console, with no PTY or proxy. It renders
over a local console or SSH's ConPTY and reads keys itself, and Ctrl+C reaches
it as input. `oscompat.ProcessTree(interactive=True, new_process_group=True)`
starts the stdlib-only `_nt_session_wrapper.py` under the base interpreter
(`python -I`). The wrapper joins a kill-on-close Job Object. It ignores SIGINT/SIGBREAK, runs the resolved
executable (or the batch transport), and exits with the child's DWORD as its
signed equivalent, because Python 3.11's `SystemExit` overflows unsigned
NTSTATUS codes. The `oscompat` start gate (a
`Local\coga-gate-<uuid>` event) exists but the supervisor does not arm it.
The parent ignores SIGINT/SIGBREAK while
the agent runs, saves and restores the stdin/stdout console modes, and polls
the sentinel every 0.25 s with no `select`.

Teardown sends `CTRL_BREAK_EVENT` to the wrapper's process group, then
`TerminateJobObject` after 2 s.
Closing the Job on every exit leaves no descendant. `repl_supervisor_nt.classify_exit`
works from the unsigned code. An untouched child is `natural` with its raw
code. A stopped one reports 0 or 124. An NTSTATUS error (≥ 0xC0000000)
other than STATUS_CONTROL_C_EXIT is a `crash` with its raw code either way.
`ReplOutcome`, `AgentSessionResult` and launch errors keep unsigned codes, and
the launch CLI and the `bootstrap/ticket/ticket.py` script convert through
`oscompat.process_exit_status` at their process exits. Liveness-interval is not
measurable without the agent's output: an armed value prints one
`[coga watcher]` warning and is ignored, and `coga launch --liveness-interval`
refuses ([coga/launch](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md#options-and-exits)).
Without a console stdout, the same Job-backed spawn returns `natural` with an
empty sentinel channel.

## Unsignalled-advance advisory

If the post-session `(status, step)` differs from the pre-spawn freeze and
no matching done signal was observed, launch and megalaunch print a yellow
stderr warning naming the task and the codex `launch_args` remedy. Missing
`COGA_*` is the likely cause, but the warning says only that it *may* be: a
human or another session could also have moved the ticket, so the
observation never establishes who did. Observation limits:

- Launch rereads the local ticket (`launch._diagnostic_ticket_state`) after
  the session. It skips the check when the target was removed or the ticket
  cannot be read or parsed. Megalaunch uses its existing post-session read.
- The warning appears only after the session ends. It never changes exit
  codes, chaining, or result handling. Bump-time detection (sniffing vendor
  environment markers) is deliberately out of scope: it would put vendor
  knowledge in core and misfire on unsupervised sessions.

## Missing files versus missing CLI

Compose, prompt-file write, and audit happen before exec, so a
`FileNotFoundError` from this call usually means a vanished context, workflow script,
or prompt destination. When `coga launch` catches `repl_supervisor.AgentCliNotFound`,
it passes the selected agent's `name`, `cli` and `cli_source` to
`agent_cli_missing_message` for the [configuration guidance](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md#agent-clis).
Other missing files go through `missing_launch_file_message`, which names
the path. On the PTY path a missing binary appears as the child's exit 127.
On Windows the child-environment resolution raises `AgentCliNotFound`
before any spawn.

## No launch preflight for the Codex sandbox grant

A `coga launch` preflight that warns or refuses when the Git common dir is not
writable or the [Codex sandbox grant](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/sandboxes/SKILL.md#codex-sandbox-grant)
is missing was considered and left out (owner-confirmed plan, 2026-10-14). A
write probe in the launch parent proves only the parent's access, not the
child's effective sandbox; a check for the config file cannot establish child
permissions, since codex permissions also come from other config layers and
profiles; and a common-dir probe misses an external `GIT_OBJECT_DIRECTORY`.
Dream's preflight works because it runs inside the launched agent. Reopening
it needs its own capability design: where the probe runs, warn versus refuse,
effective object storage, and which alternate configurations comply.

Size exception: the API, spawn ordering, and supervisor cleanup remain together because every spawn caller must preserve the same admission and exit contract.
