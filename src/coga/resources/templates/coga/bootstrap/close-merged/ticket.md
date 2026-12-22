---
title: Close tickets whose PR merged
---

## Description

Stateless script command for `coga close-merged`, a default alias for
`coga launch bootstrap/close-merged --`. The sibling `ticket.py` is the
complete implementation. No task or agent session is created for the
command itself. The owner runs it in their own checkout.

A candidate is a live (`active` or `blocked`) ticket whose `## Dev` records
a `pr:` URL ([Ticket Git record](context:coga/git)). Terminal tickets and
tickets without `pr:` are ignored. A candidate without `base:` or
`remote:` stops the run before any `gh` call. For each candidate the script
reads the PR state once with `gh pr view <url> --json state` from the
Git checkout root. The following rules apply in order.

| PR state | Ticket | Outcome |
| --- | --- | --- |
| `MERGED` | `active`, owned by the current user, on its final workflow step held by `owner`, and the checkout is on its `base:` | closed with `coga mark done <slug> --message "PR merged: <url>"` |
| `MERGED` | `blocked` | reported: unblock it first, then rerun or mark done by hand |
| `MERGED` | owned by someone else | reported |
| `MERGED` | on any other step (an agent step, a nonfinal owner step, after a rewind) | reported with its step: a merge does not finish remaining work |
| `MERGED` | checkout on another branch | reported with both names: switch to the base and rerun |
| `CLOSED` | any | reported with the URL; never canceled or written |
| `OPEN` | any | counted only |

The command runs `coga mark done` from the selected Coga root, even when
the checkout contains several workspaces. It writes `status: done`,
logs the event and runs the workflow's `exit` script. With
`git/ticket-exit` that publishes the ticket to `<remote>/<base>`
([branch step scripts](context:coga/git/step-scripts)); a workflow without an `exit`
script publishes nothing until the session ends. The script itself never
writes a ticket.

`--dry-run` prints what would be closed and reported and runs no
`coga mark done`. A read-only launch (`coga launch --read-only
bootstrap/close-merged`) refuses without `--dry-run`. The run ends with a
one-line summary: closed, reported and open counts.

In the [recurring worktree](context:coga/recurring), the runner's
publication remote and base take the place of the checked-out branch.
Both must match the ticket's Git record. Report mismatches without
closing them. The worktree must stay detached. The normal `mark done`
and workflow exit still run, with `git/ticket-exit` leaving publication
to the recurring batch.

The command stops at the first failure. Outside that worktree a detached
`HEAD` refuses before any `gh` call (exit 2). Missing `base:` or `remote:`, a missing or failing `gh`,
invalid JSON and unknown PR states stop the run with exit 1. An earlier
ticket's exit can update the checkout. Before each close, the command
stops with exit 1 if the ticket has changed or the checkout has left its
base branch. Review the changes and rerun the command. A failed
`coga mark done` stops it with that command's exit code. The output names
the affected ticket, includes any `gh` diagnostic and lists earlier closes
with partial counts. Those closes stand. If the workflow's `exit` failed,
`mark done` has already written the ticket locally. Fix the cause and run
`coga sync <slug>`.

For a local fork (for example closing other owners' tickets, or adding a
review step), copy this whole directory to `coga/bootstrap/close-merged/` as
specified by [coga/edge-code](context:coga/edge-code).
