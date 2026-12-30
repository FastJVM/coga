---
name: coga/configuration
description: The shared `coga.toml` versus machine-local `coga.local.toml` split, each file's key allowlist, fail-loud unknown-key and migration errors, and where `env:` indirection works.
---

# Configuration

Coga reads two files from the Coga root:

- **`coga.toml`**, committed: repo policy every clone must agree on.
- **`coga.local.toml`**, gitignored: facts about this machine and operator.
  `COGA_LOCAL_CONFIG` can point a process at an absolute path instead, so a
  Coga process in another checkout of the same repo reads the operator's
  local settings. A [recurring worktree](../recurring/SKILL.md#checkout-policy)
  limits its override to its own Coga root. Commands a job runs in another
  checkout read that checkout's local settings.

Both are validated against fixed schemas on every command that loads config.
Two invocations read neither file, so neither validates config nor sweeps
state: `coga --version`, and `--help`/`-h` under a built-in command (for
example `coga launch --help`). Top-level `coga --help`
still loads config to list the repo's `[aliases]`. Never commit real
credentials. Use indirection ([coga/secrets](../secrets/SKILL.md)).

## Choosing an agent

Interactive init declares the agents whose CLI it found on `PATH` and comments
out the `[agents.*]` table of every other supported agent. So with one agent
installed you need no config edit: that agent is the only declared type and
therefore the default. To add another, install its CLI and uncomment its table
in `coga/coga.toml`. Non-interactive init, and an interactive init that found
no agent CLI, comment nothing out, so the file declares every supported agent
and the first declared table supplies the default
([coga/init](../init/SKILL.md)).

Init disables a table by adding one `# ` only to its header and key lines. The
packaged explanatory comments between and after those keys, including the
`# peer` example, were already comments and stay as shipped.
To re-enable the table, remove only that leading `# ` from the
`[agents.<name>]` header and its key lines; stripping `# ` from the whole
region turns prose into invalid TOML, which config load (and so
`coga validate`) reports.

In a repo that declares both, choose which one new tasks get with this
top-level setting, placed before any `[table]` in `coga/coga.local.toml`:

```toml
default_agent = "codex"
```

This does not change a ticket that already names its agent or select the interviewer
for `coga chat` and `coga ticket`. Use `coga chat --agent codex` or
`coga ticket "Your task title" --agent codex` for those sessions.

One limit to know in a repo that declares Codex but not Claude Code. The
packaged `coga chat` and `coga ticket` tickets pin `agent: claude`, and a
`--agent` override cannot repair a pin that names an undeclared type, so
`coga chat` fails there even with `--agent codex`; `coga ticket --agent codex`
works, because authoring checks the override first. `coga build` works, because
init points its ticket at the agent it found. Uncommenting `[agents.claude]`
gets `coga chat` past that routing check, since the pin is a name matched
against this file — but the session then needs the `claude` binary like any
other launch. Making those commands agent-agnostic is the real fix and is
tracked separately.

The comments beside `default_agent` and `[agents.*]` in the
[shipped configuration](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/coga.toml)
own precedence and routing details. Workflow roles and peer selection are
explained in [coga/workflows](../workflows/SKILL.md); the
[first-task walk](../first-task/SKILL.md) covers the prerequisites for a PR
with either one agent or a peer reviewer.

## Adding another agent

Coga ships tables for Claude Code and Codex, but any CLI that opens an
interactive session with a first message can be a third type. OpenCode is the
example here; it was run live on Linux only.

1. **Find how the CLI takes its first message.** Coga passes the composed
   prompt as the last positional argument. OpenCode reads a positional as a
   directory to open and takes the message through `--prompt`, so it needs
   `prompt_flag = "--prompt"`. Check the CLI's `--help`, then try it by hand
   with a two-line message: it must open the interactive session, submit the
   message by itself and keep the line break.
2. **Check that its shell inherits the launch environment.** Run
   `COGA_PROBE=1 <cli> ...` and ask the agent to print `$COGA_PROBE`. Without
   the `COGA_*` variables, `coga bump` cannot credit the agent or close the
   session. OpenCode passes this check. Codex needs `--no-daemon` in
   `launch_args` for it.
3. **Add the table**, in `coga/coga.local.toml` for one machine or
   `coga/coga.toml` for the team:

   ```toml
   [agents.claude]
   peer = "codex"

   [agents.codex]
   peer = "claude"

   [agents.opencode]
   cli = "env"
   file = "AGENTS.md"
   launch_args = '''
   OPENCODE_CONFIG_CONTENT='{"enabled_providers": ["opencode"], "provider": {"opencode": {"whitelist": ["deepseek-v4.1-flash-free"]}}}'
   opencode -m opencode/deepseek-v4.1-flash-free
   '''
   prompt_flag = "--prompt"
   peer = "claude"
   ```

   **Check the model before launch.** OpenCode can silently replace an
   unknown model with a default subject to different data terms. `--prompt`
   submits before you can check the screen. Run `opencode models --refresh`
   because the cached list can be stale. Stop if the refresh fails or the
   exact `provider/model` after `-m` is missing from the list.

   The example limits fallback to one provider and one model. When changing
   models, keep the model ID in `whitelist` in sync with the part after
   `opencode/` in `-m`. On POSIX, `env` sets the variable for this invocation.
   If `opencode` is missing, `env` reports the error.

   With three types, set `peer` on every type: an `other-agent` step refuses
   a main agent that has none. If a table already exists in the file, add the
   key to it. A peer-only local table extends a complete shared one, so where
   init commented the shared table out, also give `cli` and `file`. Every Coga
   that reads the file must know `prompt_flag`; an older one rejects it as an
   unknown key.
4. **Verify with a small ticket** in a disposable repo. Pick a workflow
   with an agent step followed by an owner step. Run
   `coga launch <slug> --agent opencode` and check that the session ends
   at the owner step without a "saw no done signal" warning. The ticket's
   `events.log` should credit the bump to `agent:opencode`.

Gemini CLI settings, probed on version 0.66.0 (Linux, Node 24, 2026-10-28).
No authenticated ticket was run end to end, so step 4 still applies:

```toml
[agents.gemini]
cli = "gemini"
file = "GEMINI.md"
session_id_flag = "--session-id"
peer = "claude"
```

- A positional prompt opens the interactive session, so it needs no
  `prompt_flag`. Do not put `--prompt-interactive` in `launch_args`: it takes
  a value, and Coga inserts the session ID arguments after it.
- It has no session-name flag, so leave `name_flag` unset.
- Its shell passes the `COGA_*` variables through.
- Its shell clears Git's `credential.helper` and disables prompting, so an
  HTTPS push that relies on a credential helper fails inside the session even
  when it works in your own shell. Use another authentication route and test
  a push from inside Gemini.

With a configured or built-in `discussion` template, `coga chat` and
`coga ticket` pass the prompt as system or developer context. The interview
kickoff is a separate message, preceded by `prompt_flag` if set. Without a
template, both commands send the prompt as the first message, with the
interview's kickoff token as its last line.

Limits with OpenCode, most of which apply to any agent added this way:

- The composed prompt appears as the first chat message, so chat and interview
  sessions start with a model reply and are titled from the prompt.
- `coga usage` reports its sessions as unknown
  ([coga/usage](../usage/SKILL.md)).
- `coga init` does not detect it.
- On Linux, a prompt over 120,000 bytes is delivered as a pointer to a
  temporary file outside the repo. Stay present, check the requested path
  against the prompt file Coga printed and choose "Allow once" for each
  read. "Allow always" can grant access to the entire shared directory
  (`/tmp/*`). In an unattended queue the spinner behind the question
  does not delay the [quiet check](../launch/SKILL.md#quiet-checks-and-handoff).
  Esc can dismiss the question, letting OpenCode answer the check and continue.
- When Coga stops OpenCode, its final lines can overwrite the agent's exit
  banner. The terminal remains usable.
- Coga passes `launch_args` through without checking model names. If the
  whitelist in step 3 matches no available model, OpenCode 1.18.9 can show
  "No provider selected".
- One Esc does not interrupt a command OpenCode is running, so a session-limit
  wrap-up request waits for that command to finish. It shows only a spinner
  while a command prints nothing. If that lasts longer than
  `liveness_interval`, the quiet check may go unanswered and stop the session,
  so raise the interval for such jobs.
- OpenCode loads its global configuration in every launch. The tools of a large
  MCP server can fill a free model's context before any work starts, and they
  are available to that model.
- Free models change without notice, and every prompt carries repo content to
  the model's provider. Read the provider's data terms first.

## Allowlists

`coga.toml` top level: `version` (must be `1`),
`default_agent`, `owner`, `agents`, `notification`, `git`, `launch`, `ticket`, `aliases`,
`extensions`, `layout`, `autofix`, `telemetry`, `recurring`, `session`.

`coga.local.toml` top level: `user`, `default_agent`, `agents`,
`notification`, `git`, `upstream`, `telemetry`, `authoring`, `launch`.

`[git]` is obsolete in both files. Its keys are still shape-checked, but Coga
no longer reads them, and `coga validate` warns `obsolete-key`. Delete the
table.

`default_agent` is a string in both files. The local value wins, and each
present value must name a type in the merged `[agents.*]`; it is validated at
load. Precedence, when a ticket fixes its choice, and what it does not move are
explained beside the key in the shipped `coga.toml`.

| Table | Keys | Where |
|---|---|---|
| `[agents.<name>]` | `cli`, `file` (both required), `mode`, `name_flag`, `session_id_flag`, `launch_args`, `prompt_flag`, `discussion`, `peer` | both; local overlays shared key by key (explained in the shipped `coga.toml`) |
| `[notification]` | `channels`, `slack` | both |
| `[notification.slack]` | `webhook`, `important_webhook`, `enabled`, `gifs`, `users` | both; local wins ([coga/notifications](../notifications/SKILL.md)) |
| `[recurring]` | `idle_days` (non-negative integer, default `14`; `0` disables inactivity gating) | shared only |
| `[session]` | `exit` (step script ref run when the outermost `coga` process ends, default `"git/session-exit"`; `""` disables session publication, for example in a repo not using Git); see [session publish](../git/session-publish/SKILL.md) | shared only |
| `[launch]` | `liveness_interval`, `session_limit`, `megalaunch_task_budget` | shared only |
| `[launch]` | `work_dir` | both, local wins ([coga/launch](../launch/SKILL.md#run-state)) |
| `[ticket]` / `[ticket.fields.<name>]` | `fields` / `description`, `values`, `default`, `required` | shared ([coga/tickets](../tickets/SKILL.md)) |
| `[layout]` | `contexts` | shared only ([coga/context-layout](../context-layout/SKILL.md)) |
| `[autofix]` | `contexts` | shared only ([coga/recurring/autofix](../recurring/autofix/SKILL.md)) |
| `[upstream]` | `checkouts` | local only |
| `[authoring]` | `agent` | local only ([coga/tickets/authoring](../tickets/authoring/SKILL.md)) |
| `[telemetry]` | `enabled` (boolean only) | both; retired: accepted and shape-checked so old configs load, but inert |

`[launch].work_dir` is an absolute path string with `~` expanded at
config load. Both files are checked for shape. Launch checks whether the
effective directory exists and can be used.

The split is deliberate. `[layout]` and `[autofix]` are team policy: one
clone must not resolve a context ref somewhere another clone does not.
`[upstream] checkouts` is the mirror image. It names absolute paths to other
repos on this machine, so it is accepted only locally and validated for
shape alone: a list of non-empty strings, `~` expanded, required to be
absolute. A path missing on disk still loads and is skipped by its consumer,
because failing config load would brick every command when a client repo
moves. `[authoring] agent` is local for the same reason: which agent an
operator authors tickets with (say, while one agent's quota is exhausted) is
a fact about that operator. Load checks only its shape; the name is checked
against `[agents]` when authoring resolves it, and `COGA_AUTHORING_AGENT`
overrides it. `user` is always local and never guessed
([coga/init](../init/SKILL.md#the-operators-name)).

## Unknown keys fail loud

Any unrecognized key at any level of a fixed-schema table, in either file,
raises `ConfigError` naming the offender and listing the allowed keys. A
misspelled `[notification.slak]` therefore stops every config-loading command
instead of silently resolving to "no webhook".

Free-form maps are exempt because their keys are data: `[aliases]`,
`[extensions]` (a repo-owned namespace Coga passes through uninterpreted),
`[notification.slack.gifs]`, and `[notification.slack.users]`.

Known-but-removed or misplaced keys raise tailored errors **before** the
generic check, so the actionable message survives:

- `[assignees]` and `[megalaunch]` in `coga.toml`;
- `[secrets]` in `coga.local.toml` (secrets are declared inline on tickets);
- `[authoring]` in `coga.toml` (machine-local; the install-level default is
  `agent:` in a [local bootstrap override](../tickets/authoring/SKILL.md));
- `[slack]` in either file (moved under `[notification.slack]`);
- `auto`, `skip_permissions`, `skip_permissions_argv` in any
  `[agents.<name>]`, reported against the file that contains them.

## `env:` indirection in config

Config values are otherwise literal. Exactly two fields run an `env:VAR`
reference through the shared resolver: `[notification.slack].webhook` and
`[notification.slack].important_webhook`. An unset
variable there resolves to "no webhook configured". An `env:VAR` written in
any other config field is a literal string, not an indirection, and `op://`
is not understood anywhere in config. Ticket `secrets:` are a separate,
fail-loud path.

## Other configuration surfaces

`owner` (the recurring operator), `[launch]` limits, and `[autofix]` are
owned by [coga/recurring](../recurring/SKILL.md). `[aliases]` expand to
Coga argv ([coga/cli](../cli/SKILL.md)).

`[telemetry]` is retired with the phone-home job. Coga sends no telemetry and
reads no `[telemetry]` value; the table is still shape-checked so existing
configs load. Delete it at your convenience.

`[recurring].idle_days` is team policy and cannot be overridden locally.
Booleans, negative values and non-integers raise `ConfigError`. The activity
signal, calendar boundary and sweep overrides are owned by
[recurring scheduling](../recurring/scheduling/inactivity/SKILL.md).

`[log]` is retired with the trim-log job and the shared `coga/log.md` it
trimmed. A `[log]` table fails config loading as an unknown section; delete
it.

## Launch limits

Megalaunch and recurring read shared `[launch]` settings in seconds.
`COGA_REPL_LIVENESS_INTERVAL` overrides `liveness_interval` and
`COGA_REPL_SESSION_LIMIT` overrides `session_limit`. Unset values use the
caller's defaults. Nonpositive or nonfinite settings and unparseable
environment overrides disable that setting only. Plain launch takes
explicit flags only.

| Recurring run | Quiet interval default | Session limit default |
|---|---|---|
| Unattended, POSIX | 900 seconds | 7,200 seconds |
| `--interactive` | none | none |
| Native Windows | unsupported | none |

The recurring session limit applies to each agent session, so a run with
several agent steps gets a fresh limit for each. A run stopped at the limit is
blocked. Resume longer work with `coga launch`, or raise `session_limit`.
Megalaunch has no default session limit; its task budget bounds each ticket.

Only megalaunch reads `megalaunch_task_budget`, overridden by
`COGA_MEGALAUNCH_TASK_BUDGET`. This requires finite seconds. Zero or a
negative value disables the task cap independently of the session cap.
See [megalaunch sessions](../megalaunch/SKILL.md#sessions).
