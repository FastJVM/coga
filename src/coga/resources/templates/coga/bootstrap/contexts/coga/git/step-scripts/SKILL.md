---
name: coga/git/step-scripts
description: What the packaged branch and recurring enter and exit scripts do around each step, how to recover a failed one, and manual publication with coga sync.
---

# Git step scripts

## Branch step scripts

`git/ticket-enter` runs before each step starts. It switches to the recorded
branch and carries the checkout's live ticket, attachments and pending
`coga/log/` files across the switch, including any attachment deletions,
keeping each carried file's [publish base](../session-publish/SKILL.md).

- With no `branch:` under `## Dev`, it creates `coga/<slug-part>` from `HEAD`
  (a suffixed name when taken) and records `branch:`, `base:` (the starting
  branch) and `remote:` (the base's upstream remote or `origin`).
  If the base tip still tracks loose tickets, commit their conversion on
  the base and launch again. A new branch inherits that committed tree.
- Already on the recorded branch (an earlier `exit` failed or was killed), it
  checks the tree at `HEAD`.
- It refuses a detached `HEAD`, a `branch:` without `base:` or `remote:`, a
  recorded branch that exists neither locally nor as `<remote>/<branch>`, and
  local and remote-tracking tips that have diverged. A refusal fails the step
  before any agent starts.
- It never switches onto a branch whose tree still tracks a file-form ticket
  (a loose `<slug>.md`, from before every ticket became a directory; see
  [discovery](../../tickets/discovery/SKILL.md)). It checks the target's tree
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

When local changes block the switch, Git names the files and the script
suggests `coga sync`, then launching again.

`git/ticket-exit` runs once after `coga bump`, `coga mark done|canceled` and
`coga block` have written the ticket, and when a `coga launch` session ends
without a step change, for example on Ctrl+C or `/exit`
([step scripts](../../workflows/SKILL.md#step-scripts)). Unfinished code is
then committed and pushed on the ticket branch, and the checkout returns to
the base.

In a detached recurring worktree, a completed PR ticket whose recorded
remote and base match the run's publication target stays in that batch.
The exit script returns without committing or pushing. Other detached
checkouts refuse. [Recurring publication](../../recurring/SKILL.md#publication)

1. On the ticket branch, it first refuses when the fetched base's copy of
   the ticket's `events.log` is not one this checkout extends
   ([logs](../SKILL.md#logs)). It then commits everything except `coga/tasks/**` and
   `coga/log/**` as `<slug>: handoff at <step>`, pushes
   the branch when the remote lacks its tip, and switches back to the base
   with the live ticket files and logs. The branch push uses
   `--force-with-lease=refs/heads/<branch> --force-if-includes`. Git checks
   the remote tip against the tracking ref and uses the local branch's
   reflog to check that the branch incorporated that tip before rewriting it.
   Fetching someone else's push alone cannot authorize replacing it.
   Missing reflog history can prevent a rewrite.
   Other tickets' staged changes stay staged. Unstage any
   changes to the carried ticket files before switching. On the
   base, or with no branch recorded, it only publishes. On any other branch
   it refuses.
   If `branch:` and `base:` name the same branch, the exit treats it as the
   ticket branch and commits and pushes code straight to the base, with no
   PR. No guard checks for this, by owner decision (2026-12-16), so never
   record the base as `branch:`.
   Because it commits everything outside Coga state, a process that outlives
   its step (a detached benchmark, a long export) must write outside the
   tracked tree, for example to an ignored directory, until it finishes.
   Otherwise the exit commits its partial output, and files it rewrites
   after that commit make Git refuse the switch back to the base. Copy the
   finished output in during a later step.
2. It publishes one commit on `<remote>/<base>`, built in a temporary index
   from that ref: this ticket's files and its `events.log` (even when ignored
   by a `*.log` rule).
   It includes the task directory's tracked and non-ignored attachments and
   leaves nested tickets to their own publishers. When a new run replaces an
   earlier run at the same path, the whole run tree travels together with
   the earlier run's archived history, including its children.
3. It fast-forwards the local base when it can, keeping the carried working
   files as they are.

`run.py rebase` rebases the ticket branch onto `<remote>/<base>`. It saves
the live ticket, attachments, and logs at a unique local Git ref and removes
the ref after restoring the files. If a rebase fails, use the ref printed
in the error to recover. [Ticket-enter script](../../../../workflows/_scripts/git/ticket-enter/README.md)

Commit code changes before running it. The script returns the ticket and logs
to their committed versions before Git checks the rest of the work tree, so an
uncommitted change to any other tracked file makes `git rebase` refuse with
`You have unstaged changes` after the live files are already gone from the
checkout. The ticket then shows an older copy, usually without `## Dev`, and
a second `rebase` stops with `records no branch`. The live bytes are safe: no
rebase started, so run `run.py restore <ref>` with the printed ref, then
commit the code and rebase again. The script does not check for such changes
first (known limitation, no follow-up ticket).

Both scripts stop at the first Git failure, a rejected push included, with
Git's message and local state intact; nothing retries (only the [session
publish](../session-publish/SKILL.md) rebuilds after a non-fast-forward rejection). A failed `exit` keeps
the step change written locally and makes the command exit non-zero. To
recover, fix the cause (pull, resolve the conflict, reconnect), then run
`coga sync <ticket>`; or finish the Git handoff by hand and clear the record
as described in [step scripts](../../workflows/SKILL.md#step-scripts).

## Manual publish: coga sync

`coga sync` with no argument runs the [session publish](../session-publish/SKILL.md)
now and exits with its code. It is the retry after a failed session publish
and runs even inside another `coga` process.

Run from a shell (the outermost `coga` process), it also handles every other
uncommitted change in the repository: modified, deleted, staged, and
untracked files Git does not ignore, contexts and code alike. It passes
`--leave` to the `[session] exit` script. That script
[checks the branch and index](../session-publish/SKILL.md#sync-from-a-shell)
before publishing any state. After a clean publish it proceeds as follows.

- **on a feature branch**, commits those changes there in one commit, `coga
  sync: uncommitted changes`, does not push it, and switches to the local
  base. `coga launch` (whose `enter` switches back) resumes the branch work.
  The base lacks the edits until that branch merges;
- **on the base**, fetches and fast-forwards, commits, and pushes to
  `<remote>/<base>` with no PR;
- **reports** the Coga state published, every file committed, the branch and
  commit, whether it was pushed, and the branch the checkout is on. After a
  failure it reports what completed, the cause and what is left, and exits 1.

Sync can therefore commit unfinished work and stray files, and on the base it
pushes them. Read the listed paths: a revert does not take back a pushed
secret. Running it from a second terminal while an agent works in the same
checkout commits that agent's work and switches its branch.
[Session publish](../session-publish/SKILL.md#sync-from-a-shell) lists what it
refuses. Nested in a launch it never passes `--leave`, so an agent's `coga
sync` publishes only Coga state and stays on its ticket branch. A custom
`[session] exit` script must accept `--leave`, even if it ignores it.

This is also the way off a merged or stale ticket branch, one whose commits
`<remote>/<base>` already has. The publish merges the branch's Coga state
with the base's newer copies, as described in
[the remote is the truth](../session-publish/SKILL.md), and then switches. When a real
conflict refuses there, the message calls the branch merged or stale and
gives the exact commands: replace each refused path with the base's version,
run `coga sync` to publish the rest and switch, then reapply the saved
change on the base.

`coga sync <ticket>` runs the ticket workflow's `exit` script now, with the
same ticket environment the kernel gives it after a step change. Use it
after a rejected push, after offline work, or to publish blackboard and body
edits made without a step change. For `code/*` workflows it runs
`git/ticket-exit`, so the steps above apply unchanged: it commits pending
code on the ticket branch, switches to the base and publishes the ticket.
Run `coga launch` (whose `enter` switches back) to resume branch work.

For those workflows, `coga sync <ticket>` and every step exit replace the
base's copy of the ticket's non-log files with this checkout's. Only the
event logs are checked for divergence, so a body or blackboard edit published
from another checkout without a new event is silently overwritten. If a
[session publish](../session-publish/SKILL.md) refused this ticket because
the remote changed it, do not use `coga sync <ticket>` to get past the
refusal. Reconcile with the base's copy, then run plain `coga sync`.

`coga sync <ticket>` writes no lifecycle state, and it ignores the
ticket's status. It exits with the script's code. A success clears a
recorded `exit` failure and writes no audit line; a failure records one and
logs a `checkout-failure:` line, as after a step change. A
ticket whose workflow declares no `exit` script is refused with exit 2.
Unlike the `coga sync` that v1/03 removed, the kernel performs no Git work
here; the script does. Its outermost process then runs the session publish
as any command does.

## Recurring step scripts

Shipped recurring workflows run in the temporary worktree of their sweep or
named launch ([checkout policy](../../recurring/SKILL.md#checkout-policy)),
whose single push publishes the run when the repository's work ends
([publication](../../recurring/SKILL.md#publication)). Their step scripts
therefore do no Git work:

- `git/recurring-enter` refuses a `branch:` under `## Dev`, since a period
  never runs on a ticket branch, and otherwise lets the step start.
- `git/recurring-exit` deletes a `done` `recurring/<name>` run from the
  working tree as `coga delete` would, retiring its logs, and otherwise does
  nothing. It never commits or pushes.

Delegated runs execute their own enter and exit scripts around the delegate.
A run a human finishes by hand in their own checkout is deleted there by
`git/recurring-exit`; commit and push that removal with ordinary Git.

Tickets frozen before these scripts existed (an `open-branch` step or
`git: ticket-branch`, or no `enter:`/`exit:` while their workflow now
declares them) never publish their state; `coga validate` warns
`stale-workflow` for each live one. They are rewritten by
`coga launch bootstrap/migrate-step-scripts`, a temporary command ticket.
Review the report before running with `-- --apply`. When a branch holds the live ticket, the migration publishes
that state to the base and restores the branch's task tree to its
merge-base version in one atomic push. Reconcile any reported
conflicts, unpublished branch work or different recorded base first.
`-- --path <ticket>` rewrites a ticket in the working tree for manual
recovery; a relative path resolves against the directory `coga` was run
from.
