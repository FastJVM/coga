---
name: coga/script-tickets
description: The deterministic `ticket.py` launch phase — its exact classifier, environment, reloads, chaining into and out of agent steps, completion attribution, and the `COGA_TASK_*` metadata contract it shares with agents and recipes.
---

# Script tickets (`ticket.py`)

A ticket owns deterministic work by carrying one file named exactly
`ticket.py` beside `ticket.md`. There is no execution-mode field, no plugin
scan, no import of ticket code, and no frontmatter switch; step contexts
stay prompt contracts. Registered `coga run` recipes remain the
repository-independent command surface (`coga/extension-model`); a script may
call them through `runner.run_recipe`, or run edge code through
`runner.run_entry`.

A packaged `ticket.py` is the job's full implementation; a local copy is a
fork. Distribution, forks and upgrades are in
[coga/edge-code](../edge-code/SKILL.md).

## Classifier

The current workflow step's `run: <script-ref>` names a directory containing
`run.py`. It resolves to `<coga root>/workflows/_scripts/<ref>/` first, then
to the packaged `bootstrap/workflows/_scripts/<ref>/`
([step scripts](../workflows/SKILL.md#step-scripts)). A selected
directory with a missing or unreadable script is an error. A script step
requires an agent-held role. A step without `run:` uses the `ticket.py`
beside the task's `ticket.md`, when one exists. Stateless bootstrap
targets continue to use `ticket.py`.

Bootstrap definitions are selected as a directory. When the package ships
`ticket.py`, a local override needs its own readable `ticket.py`. Restore
the packaged script entry beside the local `ticket.md` or remove the
override to use the packaged directory. Launch and help report incomplete
overrides when resolving the workspace.

## One deterministic phase

The script runs with the current Python interpreter and ticket environment.
A stateful script receives no trailing arguments. A stateless command may
declare its own arguments. It runs from the host repo root and receives
`COGA_INVOCATION_CWD`, the directory the command was invoked from, so it can
resolve a relative path operand the way the caller wrote it. Because the
host root can hold a second Coga workspace above the selected one, a command
script loads its configuration from `COGA_COGA_OS_ROOT` rather than
rediscovering it from the working directory. A script and its siblings import
only the standard library, the dependencies declared in Coga's
`[project.dependencies]`, public `coga` modules, and bare-name siblings
(packaged Git scripts also import the `git/_lib` helpers through
`coga.paths.script_library`; see [coga/edge-code](../edge-code/SKILL.md)); a
package that is merely installed transitively (such as `click` under `typer`)
is not guaranteed in the launched interpreter. The launcher checks secrets before executing code
and records the local outcome. A nonzero exit ends the phase and reports
failure. A blocked ticket requires `coga unblock --answer` before running its
script.

## Stateless command help and interrupts

A bootstrap script receives trailing argv after launch's `--`. Its own `--`
ends option parsing: only exact `--help` before that separator requests help.
Launch detects this before ordinary configuration and session setup. Help
works without a user, agent or repository; a valid workspace resolves local
overrides first, while missing or invalid configuration uses the package.
The child runs from the host repo root, or the invocation cwd outside a repo.
Help resolves no secrets and performs no refresh or audit write.
Its inherited environment loses task and supervision identity and gains
`COGA_SCRIPT_HELP=1`. Each command script must check this at its command body
and exit 2 before effects: a value-taking option can consume `--help` as its
value rather than displaying help. Normal execution clears the help marker.

While an ordinary stateless child or its `--help` run is active, the parent installs no-op Python SIGINT and
(on Windows) SIGBREAK handlers, which reset to default in the child. It never
uses inherited ignore dispositions. Console interrupts reach the foreground
child directly; the parent waits without killing it. Parent SIGTERM forwards
once, including when received during spawn. Handlers are restored after wait.
Read-only dispatch, stateful `ticket.py` and workflow `run:` scripts, and
`enter` scripts get no such handlers: Ctrl-C kills the child and stops the
launch. A workflow `exit` script defers the interrupt like a command.
Negative signal return codes map to `128 - code`. Other statuses pass through.
Native Windows/macOS verification is performed at release.

## Chaining

[The step chain](../launch/SKILL.md#the-step-chain) governs every
handoff. A successful script that leaves the same step active hands its
work to one agent. A refusal keeps the work on disk. A new step selects
its own script before any agent session. A failed script stops the launch.
A prompt report refuses a script target, and recurring delegation requires
an agent-only bootstrap target.

On native Windows the deterministic phase still runs. Python child processes
receive `PYTHONIOENCODING=utf-8` so their standard streams match the
[CLI encoding](../cli/SKILL.md), including redirected script output. This
does not enable Python UTF-8 mode or change locale-default file decoding.

## Completion attribution

`coga bump` and `coga mark done` credit `system` when `COGA_SCRIPT_TASK`
names the target they act on; a marker naming another target has no effect.
The marker grants no owner-gate, assist, launch, or rewind authority and
bypasses no completion gate or validation. A script inside a recorded assist
still credits `system` ([human assist](../human-assist/SKILL.md)).
An assist agent keeps its verified identity; a supervised agent completion
credits the agent the supervisor spawned (`COGA_EXPECTED_AGENT`, else the
derived agent), and only when `COGA_EXPECTED_TASK` matches and the step is
agent-held. Otherwise the local human is credited. Ticket metadata and configured agents never prove an
agent ran. A later agent spawn clears the marker.

A script child receives `COGA_DONE_SENTINEL` as an empty string, which
indicates that no supervisor is polling for its completion. The launcher
clears inherited `COGA_SUPERVISED`, `COGA_EXPECTED_TASK`, `COGA_EXPECTED_STEP`,
`COGA_EXPECTED_AGENT`, and `COGA_ASSIST_AGENT`. These environment rules keep
script completion from ending an outer agent session. A stateless command
run from a supervised agent session instead receives that agent's nickname in
`COGA_INVOKING_AGENT`. It is attribution only: it says who ran the command,
not who made the decision, and grants no authority. `coga unblock` uses it. A stateless
agent-backed command ends its own session from
the agent with `coga mark done bootstrap/<name>`
([coga/cli](../cli/SKILL.md#stateless-command-completion)); the `bootstrap/slack`
FYI script never completes anything.

## `COGA_TASK_*` contract

The namespace is exactly `COGA_TASK_SLUG`,
`COGA_TASK_DIR`, `COGA_TASK_TICKET`, `COGA_TASK_BLACKBOARD`,
`COGA_TASK_STEP`, `COGA_COGA_OS_ROOT`, `COGA_REPO_ROOT`,
`COGA_SCRIPT_TASK`, `COGA_ASSIST_AGENT`, the stateless command's
`COGA_INVOCATION_CWD` and `COGA_INVOKING_AGENT`, and the
parser-only `COGA_SCRIPT_HELP` and read-only dispatch's
`COGA_SCRIPT_READ_ONLY`. There is no
`COGA_TASK_LOG`. Each launch clears every key, then sets the slug, task directory, ticket path, Coga root, and host repo root,
plus, for tasks under `tasks/` only, `COGA_TASK_BLACKBOARD` and, when a step
exists, `COGA_TASK_STEP` (`<index> (<name>)`). `TMPDIR`, `TMP`, and `TEMP`
point at disposable scratch, which Coga removes on launch exit.
[Run state](../launch/SKILL.md#run-state)
The script marker and assist
values are re-minted only at their launch boundaries. Nothing survives by
inheritance, so a stateless bootstrap target never exposes a packaged
`ticket.md` as a blackboard. `blackboard_from_env` refuses an inherited
blackboard outside the discovered root's `tasks/` tree and reports to stdout.

The design rationale for this shape and its source map are in
[coga-dev/microkernel](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/microkernel/SKILL.md#the-ticketpy-script-phase).
