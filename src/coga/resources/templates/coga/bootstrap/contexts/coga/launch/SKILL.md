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
script to switch branches. [Git](../git/SKILL.md) owns those steps.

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

Coga performs no audit, notification, usage capture, skill-view refresh,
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
interview, writing a draft or recording audit. Local scripts own their
behavior under this mode.

The shipped report aliases and the `recurring list` adapter use this same
boundary; their owning command tickets define selection and presentation.
`coga skill-status` is the mixed-procedure case: it launches the writer
ticket [bootstrap/skill-manage](../../../skill-manage/ticket.md) read-only with
a hidden reader operand, which the script routes on and which makes it refuse
every writer operand.
Use `--` before script flags so `--help` reaches the report parser. Report
help therefore describes the effective, possibly local, script and needs the
same valid repo configuration: outside a repository, or with a broken
`coga.toml`, `coga status --help` refuses with exit 2 like any other read
(owner decision, 2026-11-16, accepted over a package-only help fallback).

## Status is the signal

Draft and paused tickets activate after readiness checks. Active tickets
run their current step with no status write, so the ticket stays `active`
until a transition moves it ([coga/lifecycle](../lifecycle/SKILL.md)).
Launch validates active tickets before running the script or agent and
refuses tickets with an invalid or terminal status.

A blocked agent ticket can launch from an attended terminal with the
blocker-resolution preamble. Its status stays `blocked` until an answer is
recorded. A blocked script requires an answer before launching. See
[lifecycle](../lifecycle/SKILL.md).

## Phases and routing

First, launch resolves the current step and any deterministic phase. A step
with `run:` selects that script. Other steps use the ticket's `ticket.py`
when present. The script can advance the step or leave agent work open.
If the step routes to the owner, launch stops at that handoff. An explicit
`--agent` can start a human-step assist, with audit attribution to the
selected agent. [Script tickets](../script-tickets/SKILL.md) and
[human assist](../human-assist/SKILL.md) own the details.

## Agent preflight order

For an agent phase, launch resolves the operator and checks the terminal
and agent CLI before running the workflow's `enter` script. It resolves
secrets and prepares the prompt from the checkout `enter` left, then writes
the launch's lifecycle state and starts the session. Windows command
packaging and terminal support belong to the agent executor. Launch and
usage audit lines append to the local log.

## The step chain

An advancing script or agent hands the next step back to the supervisor.
It resolves the next executor from the current ticket file. Owner-held
steps, terminal states, blocked states and paused states stop the chain.
Agent sessions also stop on process failure or a liveness limit.

A workflow's `enter` step script runs before each step of the chain, and its
`exit` script runs inside the lifecycle command that changes the step
([coga/workflows](../workflows/SKILL.md#step-scripts)). Launch copies the
script's skill into the launch `$TMPDIR` and runs it with the ticket and tmp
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
Coga's own per-user locks, prompt files, sentinels, and skill scratch.
An attended or delegated launch holds one scope through its step chain,
including the script phase and step-start hooks. Megalaunch opens a scope
per child chain, recurring clone scripts one per run, and guided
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

Repo-wide validation reports one `legacy-state` warning for each retired
`.coga/data` or `.coga/tmp` area present in the Coga root. Each warning gives
the size and names any pending exit markers. Review the files and finish
pending handoffs before removing the retired areas by hand.
[Step scripts](../workflows/SKILL.md#step-scripts)

If the absolute token directory path exceeds 64 bytes, each launch warns
once on stderr and uses the configured path. Unix socket paths have a
limit of about 108 bytes.

## Options and exits

- `--prompt-report` prints each composed layer, exact refs, bytes, and
  `characters / 4` token estimates without spawning. It refuses a `ticket.py`
  target and never executes ticket code. It refreshes the agent-skill view
  and selects the read-only prompt path.
- `--idle-timeout` / `--max-session` (off by default) tear down a stalled or
  runaway REPL; the launch then exits 124 and does not chain.
- On native Windows the agent owns the console, so idleness cannot be
  measured: an explicit `--idle-timeout` exits 2 before any state change,
  and names `--max-session`.
  Recurring and megalaunch sessions that arm it from defaults or config warn
  once and run with `max_session` only.
- On native Windows, an agent command that no transport can represent exits
  2 before activation, audit or spawn. That means a
  pointer-form command over CreateProcess's 32,767 UTF-16 units (or cmd.exe's
  8,191 for a `.cmd`/`.bat` CLI), or a raw CR/LF in a `.cmd`/`.bat` CLI's
  title, launch option, discussion token or kickoff. The message names the
  limit or argument role, never its value. A prompt too large for the command
  line always falls back to its file pointer instead.
- Refusals exit 2. A nonzero agent or script exit propagates.

The Python launch API, its internal phases, and the shared spawn path are in
[coga-dev/internals/agent-spawn](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/agent-spawn/SKILL.md).
