---
name: coga/init
description: What `coga init` does for a fresh repo versus a clone of a repo that already uses Coga, what it writes and seeds, and how it records the operator's name.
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

`--user NAME` is required on both paths and becomes `user` in the gitignored
`coga/coga.local.toml`, the name tickets and agents use for you. It must be
non-empty with no `"` or `\`. Coga never infers it from Git or `$USER`,
because a wrong guess fails quietly against ticket `owner:` tokens.
Read-only surfaces (`coga status`, `show`, `validate`, `usage`, `--help`,
`skill status`, `recurring list`, `secret get`) work without it; everything
that creates or moves work fails with `Run coga init --user <name>`.

On an already-initialized repo (a clone carries no `coga.local.toml`), init
writes only the machine-local half: it wires the agent skill links first,
then sets `user`, editing an existing local file in place so other keys and
comments survive. It stages and commits nothing and never scans or rewrites
the committed `coga.toml`. Once `user` is set, re-running init is refused
with the upgrade, repair or `coga uninstall` menu.

## Agent CLIs

Agent-backed commands (`coga build`, `coga launch`, `coga ticket`) need an
agent CLI such as `claude` or `codex`. Coga never installs one or says where
to get one. An interactive fresh init prints one row per supported agent CLI
(`coga.dependencies.AGENT_CLIS`) saying whether its binary was found. When it
found at least one, it comments out the `[agents.*]` table of every supported
agent it did not find, so enabling one later is an uncomment. No
`default_agent` key is written: the first table still declared is the
default, and delivered tickets naming the old default are repointed at it.
When it found none, or when init is non-interactive, the packaged
`coga.toml` stays as shipped, declaring every supported agent; the next
steps say to install one. If the rewrite would not parse back to the
expected declarations, init keeps the packaged file and warns.

When a launch cannot find the configured CLI, it fails naming the table to
fix: set `cli` in `[agents.<name>]` in `coga.toml`.

## Contexts location

The shipped `coga.toml` leaves `[layout] contexts` unset, so the scaffold
lands in `coga/contexts/`. Init relocates it only when the template's own
`coga.toml` sets the key, and refuses before writing anything when that
destination already exists. Moving the root later is
[coga/context-layout](../context-layout/SKILL.md#moving-the-contexts-root).

## Migrating existing definitions

Clone setup and package upgrades leave existing local definitions in place.
To adopt package fallbacks while preserving customization, activation and
saved state, follow the
[migration and rollback procedure](../recurring/templates/package-definitions-migration.md).
