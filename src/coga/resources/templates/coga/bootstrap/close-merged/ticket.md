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
reads the PR state once with `gh pr view <url> --json state`, then:

| PR state | Ticket | Outcome |
| --- | --- | --- |
| `MERGED` | `active`, owned by the current user, on its final workflow step held by `owner`, and the checkout is on its `base:` | closed with `coga mark done <slug> --message "PR merged: <url>"` |
| `MERGED` | `blocked` | reported: unblock it first, then rerun or mark done by hand |
| `MERGED` | owned by someone else | reported |
| `MERGED` | on any other step (an agent step, a nonfinal owner step, after a rewind) | reported with its step: a merge does not finish remaining work |
| `MERGED` | checkout on another branch | reported with both names: switch to the base and rerun |
| `CLOSED` | any | reported with the URL; never canceled or written |
| `OPEN` | any | counted only |

Closing is `coga mark done` in its own process, which writes `status: done`,
logs the event and runs the workflow's `exit` script. With
`git/ticket-exit` that publishes the ticket to `<remote>/<base>`
([branch step scripts](context:coga/git)); a workflow without an `exit`
script publishes nothing until the session ends. The script itself never
writes a ticket.

`--dry-run` prints what would be closed and reported and runs no
`coga mark done`. A read-only launch (`coga launch --read-only
bootstrap/close-merged`) refuses without `--dry-run`. The run ends with a
one-line summary: closed, reported and open counts.

Failures stop the run, with no retry: a detached `HEAD` refuses before any
`gh` call (exit 2); a missing `base:`/`remote:`, a failing `gh pr view`
(missing `gh`, auth, network, unknown state) or a non-zero `coga mark done`
stops it with the ticket named (exit 1, or `mark done`'s code). Tickets
closed earlier in the run stay closed, and the output lists them. A
`mark done` whose `exit` script failed has still written the ticket
locally; run `coga sync <slug>` after fixing the cause.

For a local fork (for example closing other owners' tickets, or adding a
review step), copy this whole directory to `coga/bootstrap/close-merged/` as
specified by [coga/edge-code](context:coga/edge-code).
