---
name: coga/launch
description: What `coga launch <target>` accepts, a summary of the checkout boundary around each ticket launch, how status and routing decide what runs, the preflight order before any lifecycle write, the step-chaining supervisor's stop rules, and the `--agent`, `--prompt-report`, and liveness options.
---

# Coga launch

`coga launch <target> [args...]` starts or resumes work on one target. It is
the attended path: a human typed it. Queue draining is `coga megalaunch`
([megalaunch](../megalaunch/SKILL.md)); scheduled work is `coga recurring`.

## Targets

`coga launch <task>` opens the current step of a local ticket. A
`bootstrap/<name>` target is a stateless command or discussion ticket.
`recurring/<name>` is a period task with the repo's recurring owner policy.
A frozen recurring delegate routes through its bootstrap target.

Launch works in the invoking checkout. A workflow can use an explicit Git
script to switch branches. See [Git step scripts](../git/step-scripts/SKILL.md#branch-step-scripts).

## Read-only command dispatch

`coga launch --read-only bootstrap/<name> [args...]` runs one deterministic
bootstrap script against the invoking checkout, including dirty effective local
definitions. An alias can select it (`inspect = "launch --read-only
bootstrap/inspect"`, written on one TOML line). This mode needs neither a
configured user nor an agent or TTY. It still requires valid existing repo
configuration; it never initializes a repository.

Only a bootstrap target with the exact `ticket.py` entry qualifies. Stateful
and agent-only targets refuse with exit 2, as do combinations with `--agent`,
`--prompt-report`, or REPL/internal launch options. A vanished entry refuses;
there is no agent fallback. Arguments remain separate ordered argv elements;
the child inherits stdin/stdout/stderr and runs from the host repository root.
Stdout belongs to the script; Coga errors and alias framing use stderr.

Coga performs no audit, notification, usage capture,
checkout preparation/return, fetch, refresh, push probe, publication or CLI
exit sweep, on success or refusal. Declared secrets still resolve before
spawn, with the ordinary scoping/redaction and fresh script environment
([script tickets](../script-tickets/SKILL.md#coga_task_-contract)); outer
completion and assist authority are cleared. One subprocess's exit is the
invocation's result, using the usual process-status convention; zero completes
only this stateless invocation.

This is a cooperative procedure contract, not a Python sandbox: the selected
reader must itself avoid writes, including nested lifecycle commands. A writer
must use ordinary launch. A mixed read/write procedure chooses its invocation
policy before execution, through separate explicit invocations or a thin
argv-parsing adapter calling the same launch API. A read-only entry rejects
write operands; a child cannot upgrade its dispatch policy. Ordinary launch
remains the default and retains its completion boundary.

The read-only child receives `COGA_SCRIPT_READ_ONLY=1` for that dispatch.
The stock `bootstrap/ticket` script refuses with exit 2 before starting an
interview, writing a ticket or recording audit. Local scripts own their
behavior under this mode.

The shipped report aliases and the `recurring list` adapter use this same
boundary; their owning command tickets define selection and presentation.
Use `--` before script flags so `--help` reaches the report parser. Report
help therefore describes the effective, possibly local, script and needs the
same valid repo configuration: outside a repository, or with a broken
`coga.toml`, `coga status --help` refuses with exit 2 like any other read
(owner decision, 2026-11-16, accepted over a package-only help fallback).

## Status is the signal

Launch first checks readiness: it refuses a ticket with no workflow, an
empty `## Description`, or a terminal or invalid status, and writes any
preparation (frozen workflow, step 1, `agent:`) only after its preflights
pass ([coga/lifecycle](../lifecycle/SKILL.md#launch-readiness)). Active
tickets then run their current step with no status write, so the ticket
stays `active` until a transition moves it. Launch validates active tickets
before running the script or agent.

A blocked agent ticket can launch from an attended terminal with the
blocker-resolution preamble. Its status stays `blocked` until an answer is
recorded. A blocked script requires an answer before launching. See
[lifecycle](../lifecycle/SKILL.md).

## Phases and routing

The step’s `run:` selects a workflow script. Otherwise a sibling
`ticket.py` supplies the deterministic phase. Agent sessions use the
current operator or an authorized override. An explicit `--agent` must
name a configured agent, including when a shell variable supplies the
value. On Windows the agent owns
the console. See [options and exits](#options-and-exits).

## The step chain

Ordinary launch, recurring and megalaunch follow the same rule. Each
step can run a script, an agent, or both in that order. A stateless bootstrap
target runs just its script or one agent. A clean bootstrap agent exit
without the done signal ends the session without completing a delegate.

1. Check for a recorded exit failure, terminal status, owner handoff,
   unroutable step, blocked script, step limit and spent budget, in order.
   Only ordinary launch with an explicit `--agent` can
   [assist](../human-assist/SKILL.md) if the initial step belongs to the owner.
   Before an agent, check the caller's refusal, terminal and CLI in order.
2. Run the workflow's `enter` script if present, then reload config and
   ticket and repeat the checks in the resulting checkout.
3. Resolve the script's secrets or prepare the agent's prompt, secrets and
   command. Only then write any [launch preparation](../lifecycle/SKILL.md#launch-readiness).
4. Run the [selected script](../script-tickets/SKILL.md#classifier) at
   most once per step in this launch. If it leaves that step open, repeat
   the agent checks and preparation and run one session. A refusal keeps
   the script's work. Both phases count as one step.

After either child, check the original ticket path. If it disappeared,
the launch ends even if its slug now matches another ticket by prefix.
Stop at the first applicable outcome. A failed agent
start comes first, followed by a recorded exit failure, a missing ticket,
a block, a timeout, a nonzero exit and a terminal status. A timed-out
or failed session counts as blocked only if it recorded a new ask. An ask already
open when the session started does not count, even on an active ticket. The child exit
code survives even when another reason wins, including 124 for a timeout.
A failed exit hook after a clean child returns 1.

An active ticket on a new step starts the rule again. An agent that leaves
the same step active ends the launch, even if it answered a blocker.
An unavailable agent on a later step refuses with exit 2. Trailing
arguments reach each agent. An override follows consecutive steps explicitly
declaring `assignee: agent`. An inherited role, owner or peer ends that
continuation for the rest of the launch.

The workflow’s `exit` script runs inside the lifecycle command that changes the step or,
in an ordinary launch, when an agent session ends with the step unchanged
([coga/workflows](../workflows/SKILL.md#step-scripts)). Launch copies the
script's directory into the launch `$TMPDIR` and runs it with the ticket and tmp
environment and no secrets. A failed `enter` refuses the step before its
executor starts; after `enter` launch re-reads config and the ticket from
the checkout the script left. A recorded `exit` failure also stops a new
launch. See [step scripts](../workflows/SKILL.md#step-scripts) for recovery.
`--prompt-report` runs neither script. A ticket
whose frozen workflow still declares the removed `git:` mode is refused with
the migration's name.

## Run state

Launches keep disposable scratch outside the checkout. Scratch defaults to
the system temp directory. Set `[launch].work_dir` to an existing, writable
absolute directory outside the checkout to use another location.
`coga.local.toml` takes precedence over `coga.toml`. A launch refuses an
unusable directory before writing ticket or audit state. [Configuration](../configuration/SKILL.md)

The layout is `<work dir>/coga-<repo name>-<hash8>/<token>/`. The repository
name uses up to 32 characters, replacing each character outside ASCII
letters, digits, dot, underscore, or hyphen with an underscore. The hash is
the first eight hex digits of SHA-256 over the absolute resolved Coga root.
The private checkout directory contains a plain-text `checkout` record of
that full path. Linked worktrees use separate areas. Launch and validation
refuse an area or checkout record that is a link or names another checkout.
Launch needs read and write access to the area. Validation reports a work
directory error if it cannot list the area.

`TMPDIR`, `TMP`, and `TEMP` point at the token directory. Nested launches
create sibling tokens. `COGA_SYSTEM_TMPDIR` preserves the system temp for
Coga's own per-user locks, prompt files, sentinels, and script scratch.
An attended or delegated launch holds one scope through its step chain,
including the script phase and step-start hooks. Megalaunch opens a scope
per child chain, and guided
`coga ticket` one per interview. Exit hooks run with their own scope.
Read-only dispatch uses one scope and skips sweeping. Prompt reports and
parser-only script help create no scratch area.

Coga holds `<token>.lock` from before creating the token directory through
its removal. It removes its own scratch on normal exit, failure, or
interrupt, including read-only content that tools leave behind. On a
permission error it retries once with owner-writable directories, and
files on Windows. Symlink targets and POSIX file modes stay untouched.
A failed removal warns once per token and leaves the rest for the next
sweep. On POSIX an open unlinked file takes disk space until closed.

Launch sweeps only its checkout area. It removes tokens whose lock it can
take immediately, including stale locks with no directory, and lockless
directories at least 60 seconds old when checked under a new lock.
Repo-wide `coga validate` reports the same leftovers as `orphan-tmp` and
`coga validate --fix` removes them. If purged scratch contained a linked
worktree, `git worktree prune` clears its stale metadata.

If the absolute token directory path exceeds 64 bytes, each launch warns
once on stderr and uses the configured path. Unix socket paths have a
limit of about 108 bytes.

## Options and exits

- `--prompt-report` prints each composed layer, exact refs, bytes, and
  `characters / 4` token estimates without spawning. It refuses a `ticket.py`
  target and never executes ticket code. It selects the read-only prompt
  path.
- `--liveness-interval SECONDS` checks a quiet REPL. `--session-limit SECONDS`
  caps each agent session even under continuous output. Plain launch uses
  flags only. Both default off and nonpositive values disable each independently.
  A forced stop exits 124 without chaining.
- On native Windows the agent owns the console, so idleness cannot be
  measured: an explicit `--liveness-interval` exits 2 before any state change,
  and names `--session-limit`.
  Recurring and megalaunch sessions that arm it from defaults or config warn
  once and run with `session_limit` only.
- On native Windows, an agent command that no transport can represent exits
  2 before preparation, audit or spawn. That means a
  pointer-form command over CreateProcess's 32,767 UTF-16 units (or cmd.exe's
  8,191 for a `.cmd`/`.bat` CLI), or a raw CR/LF in a `.cmd`/`.bat` CLI's
  title, launch option, discussion token or kickoff. The message names the
  limit or argument role, never its value. A prompt too large for the command
  line always falls back to its file pointer instead.
- Refusals exit 2, except that a recorded step `exit` failure refuses the
  launch with exit 1. A nonzero agent or script exit propagates.

## Quiet checks and handoff

On POSIX a supervised REPL counts human input and PTY output that prints a
letter or digit as activity. A spinner that draws only symbols is quiet,
whether the agent is waiting for permission or running a silent command.
Repainting words or an elapsed-time counter resets the quiet clock.
If a silent command prevents the agent from answering in time, Coga stops
the session. Set the liveness interval longer than such commands.

After a quiet interval Coga sends Esc, waits 3 seconds, types a challenge
and waits another 1.5 seconds before Enter. It asks for eight distinct
letters in reverse order and a short status ending in a period. The exact
case-sensitive code in subsequent output restarts the quiet clock. This
distinguishes echo without authenticating the agent. Start the status with
`DENIED` only to report a permission denial. Coga retries Enter once after
8 seconds and stops after 120 seconds from the first Enter without a match,
even if the display starts redrawing. The reason includes reported denials
and, when available, the local time and safe status of the last reply.

A session limit reserves its last 600 seconds (half for limits under 1,200)
for wrap-up. Coga cancels checks and asks once, using the same Esc and
paste sequence, even on a busy turn. Esc can interrupt a tool or dismiss
an approval dialog. Agent approval policy stays in force. The deadline
never moves, so a very short limit may expire before Enter. A keystroke
interrupts injection. Submit or explicitly cancel a draft to allow checks
and wrap-up. Newlines inside a bracketed paste leave the draft open.
A terminal's own replies and mouse movement are not a draft.
A pending Coga command defers supervisor input and the
terminal-ticket backstop. Without a hard limit this can defer the first
Enter indefinitely. An already submitted check's grace still runs until
wrap-up begins. The matching completion signal takes priority.

The limit authorizes a task agent to write progress, remaining work,
surviving PIDs (or uncertainty) and the resume command on the blackboard,
then run `coga block`. Resume with `coga launch <ticket>`. For an owner
assist repeat `--agent <type>`. For a blocked script step first run
`coga unblock <ticket> --answer "resume"` and expect the script to rerun.
A bootstrap agent reports progress and signals completion only if finished.

A handoff is a request. On timeout Coga sends TERM to the process group
and escalates to KILL after two seconds if the agent remains alive. It
does not wait for a separate session holding the PTY. Jobs can die with
their agent or survive outside its group. Starting a detached job requires
durable paths outside launch scratch, redirected streams and a separate
session. This cannot detach an existing job and can fail under a sandbox.
Verify survival independently before relying on it.

The Python launch API, its internal phases, and the shared spawn path are in
[coga-dev/internals/agent-spawn](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/agent-spawn/SKILL.md).
