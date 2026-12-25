---
name: coga/cli
description: Command index — maps every installed `coga` command and default alias to its contract owner. Attaching it loads only this index, not the linked owners; exact syntax is `coga <command> --help`.
---

# coga CLI — command index

The installed CLI is the syntax authority: run `coga --help` and
`coga <command> --help`. This page only says which file owns each
command's behavior. Attach that topic when a task depends on it.

On native Windows, CLI stdout and stderr use UTF-8, including redirected
output. State files use UTF-8 and LF.

## Setup

| Command | Owner |
| --- | --- |
| `init` | [coga/init](../init/SKILL.md) (install first: [Get started](https://github.com/FastJVM/coga/blob/main/README.md#get-started)) |
| `uninstall` (built-in recovery) | [coga/uninstall](../uninstall/SKILL.md) |
| `build` → `launch coga-build` | [coga/init](../init/SKILL.md) |
| `secret get` (built-in parent query) | [coga/secrets](../secrets/SKILL.md) |
| `validate` | [coga/first-task](../first-task/SKILL.md) |
| `--version` | The installed package version (`unknown` without package metadata); one CLI serves every repo, so there is no per-repo version |

## Tickets and state

| Command | Owner |
| --- | --- |
| `create` | [coga/tickets/authoring](../tickets/authoring/SKILL.md) |
| `ticket` → `launch bootstrap/ticket --` | [coga/tickets/authoring](../tickets/authoring/SKILL.md) |
| `show` → `launch --read-only bootstrap/show --` | [report ticket](../../../show/ticket.md) |
| `status` → `launch --read-only bootstrap/status --` | [report ticket](../../../status/ticket.md) |
| `owner` | [coga/tickets](../tickets/SKILL.md#owner-and-relationships) |
| `mark`, `bump`, `block` | [coga/lifecycle](../lifecycle/SKILL.md), [coga/workflows](../workflows/SKILL.md) |
| `unblock` → `launch bootstrap/unblock --` | [command ticket](../../../unblock/ticket.md) |
| `sync` (publish Coga state and, from a shell, commit other changes and push on the base or return to it from a feature branch) and `sync <ticket>` (rerun the ticket workflow's `exit` script) | [coga/git/step-scripts](../git/step-scripts/SKILL.md#manual-publish-coga-sync), [coga/workflows](../workflows/SKILL.md#step-scripts) |
| `delete` | [coga/tickets/discovery](../tickets/discovery/SKILL.md#deleting-a-task) |
| `retire` → `launch bootstrap/retire --` (manual, one ticket: deletes a done ticket, launches a review for a canceled one; Dream's Phase 4 retires eligible done and canceled tickets on its weekly run) | packaged `bootstrap/retire/ticket.md`, [coga/lifecycle](../lifecycle/SKILL.md) |
| `close-merged` → `launch bootstrap/close-merged --` (closes the owner's final-gate tickets whose PR merged; `--dry-run` previews) | [command ticket](../../../close-merged/ticket.md) |
| `resolve-conflicts` → `launch bootstrap/resolve-conflicts` | [coga/git](../git/SKILL.md) |
| `merge-prs [PR]` → `launch bootstrap/merge-prs` (addresses comments on, verifies, reviews and merges open PRs at the owner gate, then runs `close-merged`; manual only, never a recurring job) | [command ticket](../../../merge-prs/ticket.md) |
| `launch bootstrap/migrate -- [--apply]` (no alias; after an upgrade, in every checkout: converts loose tickets, keeps `created:` and recurring serviced periods from `coga/log.md`, then deletes it; drops deleted step contexts from frozen workflows) | [command ticket](../../../migrate/ticket.md) |

## Running work

| Command | Owner |
| --- | --- |
| `launch` | [coga/launch](../launch/SKILL.md); script phase: [coga/script-tickets](../script-tickets/SKILL.md) |
| `chat` → `launch bootstrap/orient` | [coga/launch](../launch/SKILL.md) |
| `megalaunch` → `launch bootstrap/megalaunch --`; `pick` → `launch bootstrap/megalaunch -- --pick` | [coga/megalaunch](../megalaunch/SKILL.md) |
| `recurring` (`--force`, `--all`, `launch`) | [coga/recurring](../recurring/SKILL.md) and its children |
| `recurring list` → `launch --read-only bootstrap/recurring-list --` (fixed adapter) | [report ticket](../../../recurring-list/ticket.md) |
| `dream` → `recurring launch dream` | [Dream template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/dream/ticket.md) |

## Extension, integrations, and records

| Command | Owner |
| --- | --- |
| `run <recipe>` and `[aliases]` | [coga/extension-model](../extension-model/SKILL.md) |
| `slack` → `launch bootstrap/slack --` | [coga/notifications](../notifications/SKILL.md); packaged `bootstrap/slack/ticket.md` |
| `usage` → `launch --read-only bootstrap/usage --` | [report ticket](../../../usage/ticket.md); [read API](../usage/SKILL.md) |

## Stateless command completion

`coga mark done bootstrap/<name>` ends a stateless agent-backed command's
supervised session; it is that command's only completion signal (`coga
slack` is a non-terminal FYI for every target). It writes no ticket, runs no
workflow or completion gate, and posts no notification: the command's own
roll-up FYI is the notification. It appends one `done (stateless command)`
audit line, credited as `agent:<name>` from the command ticket's `agent:` or
the configured default (the FYI rule; a lifecycle exception, since no
supervised task identity exists to verify). A local append completes the audit.
`--message` exits 2 before any effect, as do the other `mark` verbs on a
bootstrap ref.

`coga slack --task <ref> --message --help` exits 2 without posting: the
launch help marker makes the script refuse a `--help` its `--message` option
consumed. `coga slack --help` prints the script's usage.

## Aliases and recipes

This section owns both lists. Default aliases (the `→` rows above) are argv
rewrites that dispatch even when `coga.toml` omits them; a repo adds or
overrides them in `[aliases]`.

Every command run as the outermost `coga` process publishes the session's
Coga state when it ends ([session publish](../git/session-publish/SKILL.md)),
except help, `--version`, read-only launches (`status`, `show`, `usage`),
`recurring` and its subcommands, `run recurring-scan`, `init`, `uninstall` and
`sync` with no argument, which
publishes itself. The command keeps its own exit status if automatic publication fails.
`coga sync` retries publication and returns the publisher’s exit status. From a
shell it also commits every other change ([manual publish](../git/step-scripts/SKILL.md#manual-publish-coga-sync)).

`sync` is reserved for the built-in. Rename or remove an existing `[aliases]`
entry named `sync` before running commands in that checkout.

`coga run` accepts `recurring-scan` and `delete-task`.
How both mechanisms behave, and why a new command usually
belongs at the edge, is in [coga/extension-model](../extension-model/SKILL.md).
