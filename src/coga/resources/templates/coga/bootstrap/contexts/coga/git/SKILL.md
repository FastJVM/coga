---
name: coga/git
description: Work with tickets on ordinary Git branches; ticket state lives on the base.
---

# Working with Git

Coga writes tickets and audit lines in the current checkout, including
outside Git. Packaged branch workflows use enter and exit scripts to put
code on the ticket branch and ticket state on the base. Use ordinary Git
and `gh` for sharing work and cleaning up merged branches.
[Step scripts](../workflows/SKILL.md#step-scripts)

Child topics:

- [Git step scripts](step-scripts/SKILL.md): what the branch and recurring
  `enter` and `exit` scripts do, recovering a failed one, and `coga sync`.
- [Session publish](session-publish/SKILL.md): how ticket state and logs
  reach the base when the outermost `coga` process ends.
- [Format migration bridge](format-migration/SKILL.md): the temporary
  launch-time migration of legacy ticket and recurring state.

## Checkout policy

Use ordinary Git branches in the checkout where the work started. If a
branch switch would disrupt work in progress, coordinate with the person using
the checkout before switching. [Recurring work](../recurring/SKILL.md#checkout-policy)
is the exception: it always runs in its own temporary linked worktree, never
in the owner's checkout, and uses the
[recurring step scripts](step-scripts/SKILL.md#recurring-step-scripts). The branch step scripts switch between the base and the
ticket branch, so Git's own refusal to switch over conflicting local changes
applies. They assume one live session per checkout and do not detect a second
launch switching branches, so parallel ticket work needs separate checkouts.

## Ticket Git record

Use one line per field in the blackboard's `## Dev` section. Each workflow step
updates its own fields and preserves other lines.

```text
branch: <name>
base: <branch>
remote: <name>
reviewed: <full commit OID>
pr: <full /pull/ URL>
```

`git/ticket-enter` records branch, base and remote. The
`coga/steps/code/peer-review` step records the final reviewed head.
`git/push-and-open-pr` records the PR URL. Workflow gates read branch and PR
from this record. If a needed field is missing or disagrees with Git or
GitHub, stop and resolve the discrepancy.

## Branch to merge

Code lives on the ticket branch; the ticket, its `events.log` included, lives
on the base. Commit implementation and review changes without
`coga/tasks/**` or `coga/log/**`, so a PR carries no ticket
state and another ticket's edits never block it. The `exit` script publishes the ticket at every
step change, so `coga status` on a fresh clone of the base shows it current.
Leave edits under `coga/tasks/**` uncommitted. Step exit publishes the
current ticket and its [attachments](step-scripts/SKILL.md#branch-step-scripts). The
[session publisher](session-publish/SKILL.md) handles working edits to other tickets.

Before pushing, the [PR script](../../../workflows/_scripts/git/push-and-open-pr/README.md)
fetches the base and checks every branch commit since the merge base. When
none touches a path outside `coga/tasks/**` and `coga/log/**`, the script
checks that each net change committed on the branch matches the fetched
base. A mismatch stops the step with both branches intact. Reconcile the
named paths on the base and publish them before retrying.

With no PR diff, the script records `pr: none (no diff; deliverables on <base>)`
under `## Dev` and runs `coga mark done`. The message says there was no PR
and points to the blackboard. Record pending owner decisions there because
this skips owner review. After step exit returns to the base, the script
deletes the ticket branch locally and on the remote. A failed delete warns
and leaves the ticket done.

For a branch with any non-state commit, even one later reverted, the PR
script pushes the branch, opens or updates the PR, records the URL and
bumps as its last action. The owner reviews and merges the PR, or runs
[`coga merge-prs`](../../../merge-prs/ticket.md) by hand to address, verify, review
and merge it while its ticket waits at that gate; the final bump publishes
`status: done` to the base, before or after the merge. After merging,
`coga close-merged`, run on the base or in the recurring worktree,
closes each of the owner's eligible tickets
waiting at its final owner gate whose PR merged, through `coga mark done`
and the workflow's `exit` script ([command ticket](../../../close-merged/ticket.md)). The
agent-merge workflow merges and then bumps in its merge script.

Coga does not delete a ticket's branch after its PR merges. Deleting merged
heads is optional. [Dream Phase 4](../../../../recurring/dream/ticket.md#phase-4--retro)
lets Retro process a done ticket when all local and remote tips of its
recorded branch are ancestors of the fetched base. A squash or rebase can
leave the original tip outside that history, keeping the branch live.

Before handing off code, reconcile with the base: run the local or packaged
`git/ticket-enter/run.py rebase` with the ticket environment, which rebases
the branch onto `<remote>/<base>` and keeps the live ticket files and logs across it.
Rebase even when the branch is already pushed. The `exit` script can replace
the published tip with the rebased one. Do not merge the old tip back in
because a later rebase would replay it.
Inspect staged, unstaged and committed work separately. Preserve unique
changes on both sides. If Git reports a conflict, a failed push, or
unexpected dirt, keep local state, report the failure, and resolve it before
retrying.

## Logs

Coga commands append events; agents and humans never edit a log.

- **Ticket log**: `<ticket dir>/events.log` holds every event of a live
  ticket. It is a CLI-written [attachment](../tickets/SKILL.md) and
  publishes with the ticket at each step exit.
- **Retired log**: deleting or retiring a ticket (`coga delete`,
  `coga retire`, recurring cleanup) first moves each
  `events.log` in its tree to `coga/log/retired/<ref>.log`, appending when
  the file exists. A failed move leaves the rest in place; a retry finishes
  it with each record once. Pending files under `coga/log/` are carried
  across branch switches and never reach a code branch; the
  [session publish](session-publish/SKILL.md) publishes them.
- **Session log**: events whose ref has no ticket directory (bootstrap
  targets, `system`) and recurring sweep outcomes go to
  `coga/log/<session-id>.log`, one tracked file per session. The id is
  `<UTC %Y%m%dT%H%M%SZ>-<12 hex>`, so names sort by start and never collide
  across clones. The outermost `coga` process creates it and exports
  `COGA_SESSION_ID` and `COGA_SESSION_ROOT`; nested processes write the same
  file. A process outside the CLI creates an id on its first write. The
  session publish adds session logs by blob, so a user `*.log` ignore rule
  does not hide them.
- **Retired file**: Reports and state publishers ignore `coga/log.md`.
  A dirty copy can block a branch switch or enter a code commit. Before
  resuming branch work, run `coga launch
  bootstrap/migrate -- --apply`. It keeps each ticket's creation time and each
  recurring template's serviced period from it, best-effort, then deletes
  it; its committed history stays in Git and unpublished lines are lost.
  Run the migration in every checkout, then commit the result. `coga
  validate` warns (`legacy-shared-log`) while the file exists, and recurring
  commands refuse a template whose serviced period is only in its legacy
  ledger. Remove the old `/log.md merge=union` rule from
  `coga/.gitattributes` after migration.

Readers collate these files, parsing each on its own. `coga usage`
([coga/usage](../usage/SKILL.md)) and idle detection read every file. `coga show` combines matching session log lines with the
live ticket’s `events.log`, ordered by timestamp. This includes recurring
sweep outcomes and the recorded history of bootstrap commands. The `coga status` updated
column reads the displayed tickets' logs. Hidden terminal
tickets do not contribute log reads.

Only one checkout holds a ticket at a time. This is a convention, not a lock:
launch does not check whether another checkout has the ticket open, so a second
clone can launch it without a warning. If a launch was killed, [publish its
state](session-publish/SKILL.md) from its checkout before resuming the ticket
elsewhere. A published launch claim with an explicit takeover was declined on
2026-12-24: one observed incident did not justify it, and merging divergent
event logs breaks the exclusion it relied on. A [session publish](session-publish/SKILL.md)
can still reconcile late appends from a stale checkout. Ticket step exits
account for each ticket log the base holds under the tree they touch. A log that
stays must extend the base's bytes. A log that leaves the base (removed,
or an earlier run at a reused recurring path) must occur in the retired log
staged in the same commit, and that retired log must extend the base's copy.
Otherwise the publisher refuses before pushing anything.
