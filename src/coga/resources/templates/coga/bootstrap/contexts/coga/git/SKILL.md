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

Code lives on the ticket branch; the ticket and its `coga/log.md` lines live
on the base. Commit implementation and review changes without
`coga/tasks/**` or `coga/log.md`, so a PR carries no ticket state and another
ticket's edits never block it. The `exit` script publishes the ticket at every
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
the branch onto `<remote>/<base>` and keeps the live ticket files and log across it.
Inspect staged, unstaged and committed work separately. Preserve unique
changes on both sides. If Git reports a conflict, a failed push, or
unexpected dirt, keep local state, report the failure, and resolve it before
retrying.

## Branch step scripts

`git/ticket-enter` runs before each step starts. It switches to the recorded
branch and carries the checkout's live ticket, attachments and audit log
across the switch, including any attachment deletions.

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

1. On the ticket branch, it commits everything except `coga/tasks/**` and
   `coga/log.md` as `<slug>: handoff at <step>`, pushes the branch when the
   remote lacks its tip, and switches back to the base with the live ticket
   files and log. Other tickets' staged changes stay staged. Unstage any
   changes to the carried ticket files or log before switching. On the
   base, or with no branch recorded, it only publishes. On any other branch
   it refuses.
2. It publishes one commit on `<remote>/<base>`, built in a temporary index
   from that ref: this ticket's files and its own new `coga/log.md` lines.
   It includes the task directory's tracked and non-ignored attachments and
   leaves nested tickets alone. Other tickets' edits and unpushed local
   base commits are never published.
3. It fast-forwards the local base when it can. The working audit log keeps
   the base's entries and any unpublished local appends. Edits to existing
   local log entries require reconciliation before a fast-forward.

`run.py rebase` rebases the ticket branch onto `<remote>/<base>`. It saves
the live ticket, attachments, and log at a unique local Git ref and removes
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
- `git/recurring-exit` publishes the run's files and audit lines in a
  temporary index. Nested tickets publish their own changes. Completion of
  a `recurring/<name>` run publishes the recursive removal before deleting
  the local copy. A rejected push keeps the ticket and its exit-failure
  record for `coga sync <run>`.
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
   edit. Appends to `coga/log.md` and changes below the blackboard fence
   in `coga/recurring/<name>/ticket.md` are exempt. Untracked files,
   such as new drafts, and changes outside the Coga root never refuse.
3. A fetch of `<remote>/<base>` with an explicit refspec, then a
   fast-forward of the local base to it. Pending `coga/log.md` lines are
   carried across the fast-forward the way `git/recurring-exit` carries
   them. For a template, incoming instructions and the local blackboard both
   survive. Conflicting blackboard updates require reconciliation before
   the pull. Staged and unstaged edits keep their respective places.

A detached `HEAD`, a ticket branch, a base that is ahead of or diverged from
the remote, a refusing change, local edits to existing log lines, or a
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
`coga launch bootstrap/migrate-step-scripts`, a temporary command ticket.
Review the report before running with `-- --apply`. When a branch holds the live ticket, the migration publishes
that state to the base and restores the branch's task and audit-log paths to
their merge-base versions in one atomic push. Reconcile any reported
conflicts, unpublished branch work or different recorded base first.
`-- --path <ticket>` rewrites a ticket in the working tree for manual
recovery; a relative path resolves against the directory `coga` was run
from.

## Shared audit log

Lifecycle commands append to `coga/log.md`. The scaffold sets `merge=union`
so both sides of an append conflict survive; the `exit` script adds only its
ticket's new lines to the base's log. Log compaction snapshots the log and
preserves bytes appended before its final read. An append between that read
and the atomic replacement can still be lost. Keep compaction and routine
writes apart when possible.
