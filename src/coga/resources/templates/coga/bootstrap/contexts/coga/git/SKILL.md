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

## Checkout policy

Use ordinary Git branches in the checkout where the work started. If a
branch switch would disrupt work in progress, coordinate with the person using
the checkout before switching. A [recurring run](../recurring/SKILL.md#checkout-policy)
is the only Coga workflow that can use a disposable clone or linked Git worktree;
it uses the [recurring step scripts](#recurring-step-scripts), which never
switch branches. The branch step scripts switch between the base and the
ticket branch, so Git's own refusal to switch over conflicting local changes
applies.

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

`git/ticket-enter` records branch, base and remote. `code/peer-review` records
the final reviewed head. `git/push-and-open-pr` records the PR URL. Workflow
gates read branch and PR from this record. If a needed field is missing or
disagrees with Git or GitHub, stop and resolve the discrepancy.

## Branch to merge

Code lives on the ticket branch; the ticket, its `events.log` included, lives
on the base. Commit implementation and review changes without
`coga/tasks/**`, `coga/log/**` or `coga/log.md`, so a PR carries no ticket
state and another ticket's edits never block it. The `exit` script publishes the ticket at every
step change, so `coga status` on a fresh clone of the base shows it current.
When all deliverables live under `coga/tasks/**`, the workflow produces no
PR diff because `exit` excludes them from branch commits, publishes the
current ticket and its [attachments](#branch-step-scripts) to the base, and
leaves files outside that task, such as a project `README.md`, for a separate
commit on the base.

The PR script pushes the branch, opens or updates the PR, records the URL and
bumps as its last action. The owner reviews and merges the PR; the final bump
publishes `status: done` to the base, before or after the merge. The
agent-merge workflow merges and then bumps in its merge script.

Before handing off code, reconcile with the base: run the local or packaged
`git/ticket-enter/run.py rebase` with the ticket environment, which rebases
the branch onto `<remote>/<base>` and keeps the live ticket files and logs across it.
Inspect staged, unstaged and committed work separately. Preserve unique
changes on both sides. If Git reports a conflict, a failed push, or
unexpected dirt, keep local state, report the failure, and resolve it before
retrying.

## Branch step scripts

`git/ticket-enter` runs before each step starts. It switches to the recorded
branch and carries the checkout's live ticket, attachments, pending
`coga/log/` files and `coga/log.md` across the switch, including any
attachment deletions.

- With no `branch:` under `## Dev`, it creates `coga/<slug-part>` from `HEAD`
  (a suffixed name when taken) and records `branch:`, `base:` (the starting
  branch) and `remote:` (the base's upstream remote or `origin`).
  If the base tip still tracks loose tickets, commit their conversion on
  the base and launch again. A new branch inherits that committed tree.
- Already on the recorded branch (a session ended without a step change), it
  checks the tree at `HEAD`.
- It refuses a detached `HEAD`, a `branch:` without `base:` or `remote:`, a
  recorded branch that exists neither locally nor as `<remote>/<branch>`, and
  local and remote-tracking tips that have diverged. A refusal fails the step
  before any agent starts.
- It never switches onto a branch whose tree still tracks a file-form ticket
  (a loose `<slug>.md`, from before every ticket became a directory; see
  [discovery](../tickets/discovery/SKILL.md)). It checks the target's tree
  before switching, so the refusal leaves the checkout on the starting branch
  with the live ticket intact, and checks `HEAD` when already on the branch.
  Recover by bringing the converted base into the branch: commit or stash
  the live ticket state, then `git switch <branch> && git rebase
  <remote>/<base>` (or `git merge <remote>/<base>` once the branch's PR is
  pushed), switch back and launch again. Ticket state is never committed on
  a ticket branch, so this brings in the renames without ticket conflicts.
  Do not run `bootstrap/migrate` on a ticket branch.

An older workflow with a `git/open-branch` step uses the checked-out branch
as its base. It uses the default branch when the checkout is on another
ticket's `coga/*` branch or HEAD is detached. The step carries the live
ticket and attachments onto the new branch. Commit or unstage staged
changes to those paths before creating the branch.

`git/ticket-exit` runs once after `coga bump`, `coga mark done|canceled` and
`coga block` have written the ticket:

1. On the ticket branch, it first refuses when the fetched base's copy of
   the ticket's `events.log` is not one this checkout extends
   ([logs](#logs)). It then commits everything except `coga/tasks/**`,
   `coga/log/**` and `coga/log.md` as `<slug>: handoff at <step>`, pushes
   the branch when the remote lacks its tip, and switches back to the base
   with the live ticket files and logs. Other tickets' staged changes stay staged. Unstage any
   changes to the carried ticket files or log before switching. On the
   base, or with no branch recorded, it only publishes. On any other branch
   it refuses.
2. It publishes one commit on `<remote>/<base>`, built in a temporary index
   from that ref: this ticket's files, its `events.log` (even when ignored
   by a `*.log` rule) and any of its own new `coga/log.md` lines.
   It includes the task directory's tracked and non-ignored attachments and
   leaves nested tickets to their own publishers. When a new run replaces an
   earlier run at the same path, the whole run tree travels together with
   the earlier run's archived history, including its children.
3. It fast-forwards the local base when it can. The working `coga/log.md`
   keeps the base's entries and any unpublished local appends. Edits to
   existing local `coga/log.md` entries require reconciliation before a
   fast-forward.

`run.py rebase` rebases the ticket branch onto `<remote>/<base>`. It saves
the live ticket, attachments, and logs at a unique local Git ref and removes
the ref after restoring the files. If a rebase fails, use the ref printed
in the error to recover. [Ticket-enter skill](../../../skills/git/ticket-enter/SKILL.md)

Both scripts stop at the first Git failure, a rejected push included, with
Git's message and local state intact; nothing retries. A failed `exit` keeps
the step change written locally and makes the command exit non-zero. To
recover, fix the cause (pull, resolve the conflict, reconnect), then run
`coga sync <ticket>`; or finish the Git handoff by hand and clear the record
as described in [step scripts](../workflows/SKILL.md#step-scripts).

### Manual publish: coga sync

`coga sync <ticket>` runs the ticket workflow's `exit` script now, with the
same ticket environment the kernel gives it after a step change. Use it
after a rejected push, after offline work, or to publish blackboard and body
edits made without a step change. For `code/*` workflows it runs
`git/ticket-exit`, so the steps above apply unchanged: it commits pending
code on the ticket branch, switches to the base and publishes the ticket.
Run `coga launch` (whose `enter` switches back) to resume branch work.

It writes no lifecycle state and no audit line, and it ignores the
ticket's status. It exits with the script's code. A success clears a
recorded `exit` failure; a failure records one, as after a step change. A
ticket whose workflow declares no `exit` script is refused with exit 2.
Unlike the `coga sync` that v1/03 removed, the kernel performs no Git work
here; the script does.

## Recurring step scripts

Shipped recurring workflows stay in the original checkout on the base branch.

- `git/recurring-enter` refuses detached HEAD, a recorded ticket branch or
  a `coga/` branch. On first entry it records the current base and upstream
  remote (default `origin`). The expected base comes from the local
  `<remote>/HEAD` or the remote's default branch. Select a different fetched
  base with `git remote set-head <remote> <base>`. Without a remote it uses
  `init.defaultBranch` or `main`. Later steps check the recorded base and
  refuse divergence from the fetched remote.
- `git/recurring-exit` publishes the run's files and logs in a
  temporary index. Nested tickets publish their own changes. Completion of
  a `recurring/<name>` run publishes the recursive removal and its retired
  logs without changing local files, and deletes the local copy only after
  the push. After a rejected push, `coga sync <run>` rebuilds the same commit
  when the base and events are unchanged. The removal commit uses the later
  of the parent commit time and the latest run event time. If the push landed
  before local cleanup failed, sync finishes cleanup and catches up the base.
- The runner publishes template state, leftover removals and outcomes in
  its own commit. [Publication and recovery](../recurring/SKILL.md#publication)

Every period publish builds on the remote tip. A local base that is ahead
stops fast-forwarding after the first period publishes, and every later
period then finds a diverged base. `coga recurring` and
`coga recurring launch <name>` therefore bring the checkout to the remote
base once, before they create a run or delete a leftover:

1. The same base-branch rule as the first `enter`. Outside a Git work tree
   nothing is checked; with no publication remote, this is the whole check.
2. No modified tracked file under the Coga root, so a sweep never
   fast-forwards over, or publishes alongside, someone's uncommitted ticket
   edit. Appends to `coga/log.md` or a ticket's `events.log`, changes
   under `coga/log/`, and changes below the blackboard fence
   in `coga/recurring/<name>/ticket.md` are exempt. Untracked files,
   such as new drafts, and changes outside the Coga root never refuse.
3. A fetch of `<remote>/<base>` with an explicit refspec, then a
   fast-forward of the local base to it. Pending log bytes are carried
   across the fast-forward. For a ticket log or a file in `coga/log/`, local
   bytes must extend HEAD's bytes. Of the local and incoming copies, the
   longer one survives if it starts with the shorter one. Divergence requires
   reconciliation. For a template, incoming instructions and the local blackboard both
   survive. Conflicting blackboard updates require reconciliation before
   the pull. Staged and unstaged edits keep their respective places.

A detached `HEAD`, a ticket branch, a base that is ahead of or diverged from
the remote, a refusing change, local edits to existing log bytes, or a
fast-forward Git refuses stops the whole run with one message (exit 2), and
nothing is created. Push or reconcile the base first. When the fast-forward
moved `HEAD`, the sweep reads configuration and the recurring owner again
before it scans.

Delegated runs execute their own enter and exit scripts around the delegate.
Outside Git or without a remote, exit still deletes a finished run locally.
A clone of the local repository has that repository as `origin`, and Git
refuses a push to its checked-out base. Use a checkout configured to publish
to the hosting remote.

Tickets frozen before these scripts existed (an `open-branch` step or
`git: ticket-branch`, or no `enter:`/`exit:` while their workflow now
declares them) never publish their state; `coga validate` warns
`stale-workflow` for each live one. They are rewritten by
`python -m coga_edge.migrate_step_scripts`. Review the report before running
with `--apply`. When a branch holds the live ticket, the migration publishes
that state to the base and restores the branch's task and audit-log paths to
their merge-base versions in one atomic push. Reconcile any reported
conflicts, unpublished branch work or different recorded base first.
`--path <ticket>` rewrites a ticket in the working tree for manual recovery.

## Logs

Coga commands append events; agents and humans never edit a log.

- **Ticket log**: `<ticket dir>/events.log` holds every event of a live
  ticket. It is a CLI-written [attachment](../tickets/SKILL.md) and
  publishes with the ticket at each step exit.
- **Retired log**: deleting or retiring a ticket (`coga delete`,
  `coga retire`, recurring cleanup and promotion) first moves each
  `events.log` in its tree to `coga/log/retired/<ref>.log`, appending when
  the file exists. A failed move leaves the rest in place; a retry finishes
  it with each record once. Pending files under `coga/log/` are carried
  across branch switches and never reach a code branch. Until session-end
  publication exists, only recurring publishers and the retro deletion
  commit publish retired logs, each for the tickets it removes; others stay
  pending.
- **Shared fallback**: events whose ref has no ticket directory (bootstrap
  targets, `system`) and recurring sweep outcomes still go to
  `coga/log.md`. Per-session logs under `coga/log/` will replace this fallback.
- **Legacy file**: `coga/log.md` also keeps every line written before ticket
  logs. The scaffold sets `merge=union` on it, and the `exit` script adds
  only its ticket's new lines to the base's copy. Log compaction snapshots
  it and preserves bytes appended before its final read; an append between
  that read and the atomic replacement can still be lost. Keep compaction
  and routine writes apart when possible.

Readers collate these files, parsing each on its own. `coga usage`
([coga/usage](../usage/SKILL.md)), idle detection and the phone-home
movement count read every file. `coga show` reads the ticket's `events.log`
and its `coga/log.md` lines, ordered by timestamp. The `coga status` updated
column reads the displayed tickets' logs and `coga/log.md`. Hidden terminal
tickets do not contribute log reads.

Each ticket log has one writer: only one checkout holds a ticket at a time,
so ticket logs are never merged. As a backstop, every publication accounts
for each ticket log the base holds under the tree it touches. A log that
stays must extend the base's bytes. A log that leaves the base (removed,
or an earlier run at a reused recurring path) must occur in the retired log
staged in the same commit, and that retired log must extend the base's copy.
Otherwise the publisher refuses before pushing anything.
