---
name: coga/init
description: How `coga init` sets up a fresh repo or clone, records the operator's name, configures agent CLIs, and places the contexts scaffold.
---

# Initialize Coga

Run `coga init --user NAME` in the project directory. It creates the
`coga/` workspace, a local identity, and the agent discovery links. It
can initialize a directory with or without a Git repository. Review and
commit the shared files when ready if you use Git.

In an existing Coga workspace without a configured machine-local user,
the same invocation writes the local identity and repairs agent skill
links. It preserves the shared configuration. If the project directory
is empty, the scaffold supplies the first-run `coga build` ticket.

Init also creates the machine-local run-state areas `coga/.coga/data/` and
`coga/.coga/tmp/` (both idempotently). They live inside `.coga/`, which the
managed ignore blocks in the host `.gitignore` and `coga/.gitignore` already
list, so repos initialized earlier need no ignore change and Git never sees
the state. [coga/launch](../launch/SKILL.md#run-state) owns their contract.

## The operator's name

`--user NAME` is required on both paths and sets `user` in the gitignored
`coga.local.toml` beside `coga.toml`. Tickets and agents use this name
for you. It must be non-empty with no `"` or `\`. Coga never infers it
from Git or `$USER`, because a wrong guess can mismatch ticket `owner:` tokens.
Commands that act as the operator require this setting. Read-only surfaces
such as `coga status`, `coga show`, and `coga validate` work before you set it.

On an already-initialized repo (a clone carries no `coga.local.toml`), init
writes only the machine-local half: it wires the agent skill links first,
then sets `user`, editing an existing local file in place so other keys and
comments survive. It stages and commits nothing and never scans or rewrites
the committed `coga.toml`. Once `user` is set, re-running init is refused
with the upgrade, repair or `coga uninstall` menu.

## Agent CLIs

Agent-backed work, including `coga build`, guided `coga ticket` authoring,
and the agent phase of `coga launch`, requires the configured CLI. Install
an agent CLI such as `claude` or `codex` separately. Init can run before
you install one.

Interactive fresh init reports which supported agent CLIs it found on PATH.
If it finds at least one, it comments out the `[agents.*]` tables for the
missing CLIs. To enable one later, uncomment its table. The shipped config
has no `default_agent` key, so the first remaining table supplies the default.
If the default changes, init updates scaffolded tickets that name the former
default. If the rewrite fails, init keeps the packaged agent tables and warns.

Non-interactive init and an interactive scan that finds no agent CLIs both
keep the packaged agent tables. The next steps tell you to install an agent
CLI if init finds none. When launch or guided authoring cannot find the
configured binary, the error names the `[agents.<name>]` table. Set its
`cli` in `coga.toml` to the executable name on PATH or its full path.

## Contexts location

The shipped `coga.toml` leaves `[layout] contexts` unset, so the scaffold
lands in `coga/contexts/`. A template can set `[layout] contexts` to relocate
the scaffold during fresh init. The path is relative to the Git checkout root.
If the alternate destination already exists, init stops before scaffolding.
To move an existing root, see [coga/context-layout](../context-layout/SKILL.md#moving-the-contexts-root).

## Migrating existing definitions

Clone setup and package upgrades leave existing local definitions in place.
To adopt package fallbacks while preserving customization, activation and
saved state, follow the
[migration and rollback procedure](../recurring/templates/package-definitions-migration.md).
