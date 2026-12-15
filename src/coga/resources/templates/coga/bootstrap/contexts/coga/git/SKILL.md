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
in the error to recover. [Ticket-enter script](../../../workflows/_scripts/git/ticket-enter/README.md)

Both scripts stop at the first Git failure, a rejected push included, with
Git's message and local state intact; nothing retries (only the session
publish below rebuilds after a non-fast-forward rejection). A failed `exit` keeps
the step change written locally and makes the command exit non-zero. To
recover, fix the cause (pull, resolve the conflict, reconnect), then run
`coga sync <ticket>`; or finish the Git handoff by hand and clear the record
as described in [step scripts](../workflows/SKILL.md#step-scripts).

### Manual publish: coga sync

`coga sync` with no argument runs the [session publish](#session-publish)
now and exits with its code. It is the retry after a failed session publish
and runs even inside another `coga` process.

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
here; the script does. Its outermost process then runs the session publish
as any command does.

## Session publish

Step exits publish a ticket while it moves. Everything else a session
leaves — new tickets from `coga create`, events written after a ticket's last
step exit (usage, `script exited`, `coga owner`, Slack, unblock), session
logs, retired logs and hand edits under `coga/tasks/` — is published when
the session ends.

**Who runs it.** When the outermost `coga` process for a Coga root finishes,
`cli.main` runs the `[session] exit` step script once
([configuration](../configuration/SKILL.md); default `git/session-exit`,
`exit = ""` disables it). It runs after a normal return, an error or an
interrupt, before a supervised parent sees "done". Nested processes (an
agent's `coga bump`, launched scripts, step scripts) share the session and
never publish; the outermost `coga launch` publishes after its usage line.
An outermost `coga megalaunch` also publishes after each queue item. Not run for: help,
`--version`, read-only launches (`status`, `show`, `usage`),
`recurring list`, `init`, `uninstall`, and `coga sync` with no argument
(which runs it itself). The kernel only runs the script; it does no Git
work.

**What it publishes.** Coga state paths that differ from `HEAD` in
content, mode or type: changed, deleted and untracked files under
`coga/tasks/` (ignore rules honoured, each ticket's `events.log` included
even when ignored; parked directories and group `README.md` files
included) and pending files under `coga/log/`. Never code, `coga.toml`,
`coga.local.toml`, `context.md`, `contexts/`, `workflows/`,
`recurring/` or `coga/log.md`. A path equal to `HEAD` is not a change, so
an untouched old copy of a ticket on an old branch, or a ticket the branch
predates, is never published. Only changed entries are written into the
remote tip's tree. If adding a file would displace a remote-only directory
or one of its parent files, publication refuses and names the displaced paths.
Where Git ignores the executable bit (Windows, or `core.filemode=false`),
a regular file keeps the mode `HEAD` records for it.

**The remote is the truth.** Ticket state is pushed to the base as soon as
possible, so the remote is authoritative. With every candidate's blob and
mode read once (the snapshot), the publisher fetches
`+refs/heads/<base>:refs/remotes/<remote>/<base>` and checks each path:

- a log (`events.log`, any file under `coga/log/`) publishes when the
  remote has no copy or its bytes are a prefix of the local ones;
- any other path, a deletion included, publishes only when the remote still
  has `HEAD`'s version.

Any conflict refuses before anything is pushed, names every path, and
changes no local file. Bring the remote version in, reapply the change on
the base, and run `coga sync`; Coga does not merge. Consequences:

- an edit to a stale ticket copy refuses;
- `coga delete` publishes the removal and the retired log;
- deleting a ticket the branch never had is not a change and is not
  published, so run it on the base;
- a hand edit to `ticket.md` on a `coga/` ticket branch after the final
  step exit refuses, because `HEAD`'s copy is stale there by design.
- `coga promote-recurring` deletes the task and writes
  `coga/recurring/<name>/`; the session publish pushes the deletion, but
  `recurring/` is not session state, so the remote lacks the template until
  someone commits it. Commit the new template promptly.

**Commit and push.** One commit, `coga: session state`, built in a
temporary index from the remote tip, pushed as `<oid>:refs/heads/<base>`.
A push the remote rejects because the base moved (non-fast-forward, or a
lost ref-lock race) is rebuilt from a fresh fetch and the same snapshot, at
most three attempts in all. Any other rejection, a server hook included,
stops at once. Publishers sharing a Git common dir are serialized by
`<git common dir>/coga-session-publish.lock` (60 s, then fail loud).

**Leaving a feature branch.** Publishing never changes the current branch,
so on a branch other than the base the published paths still differ from
`HEAD`, and Git refuses `git switch <base>` over them. After a commit there,
the script prints a note with a command that discards them (`git restore`
for tracked paths, `git clean -fx` for new ones) and then switches.
[Megalaunch](../megalaunch/SKILL.md) does this itself from a `coga/*`
ticket branch.

**Cheap no-op.** With no candidates the script makes no further Git call.
Otherwise it resolves the base (`git ls-remote` only when the local
`<remote>/HEAD` symref is missing), drops candidates the tracking ref
already has, and fetches only if any remain. Dropped paths stay out of that
push even if the fetch reveals that someone changed or removed them. On a
feature branch, a later session can still see a leftover log as new if the
tracking ref already records its deletion. Remove the local copy to keep
that deletion.

**Catch-up.** After a push, or when every candidate is already on the
remote and the local base is behind, the local base follows without
rewriting working files. On the base, the candidates' target entries are
staged and `git merge --ff-only --no-overwrite-ignore --no-autostash` runs,
so an event appended after the snapshot stays a local change for the next
session. A successful fast-forward can bring down upstream code committed
since the local base. Elsewhere the publisher moves the local base with
`update-ref` when it is an ancestor and not checked out in another worktree.
A catch-up failure (a staged published path, a dirty or ignored file in the
way, or a locked local branch ref) reports a warning after a successful
push. The next session end can retry catch-up without a new commit.

**Fail loud.** A failure exits non-zero after printing
`session-exit: <cause>; state left unpublished`, followed by the
instruction to run `coga sync` to retry, on stderr. Automatic publication preserves the command’s exit status.
An explicit `coga sync` returns the publisher’s status. Nothing is dropped: the working state is the
record. Outside a Git work tree the script does nothing. With no commit yet
or no remote, it prints one line saying the state is unpublished and exits
0.

**Not published at their own end** (the next eligible session end
publishes them): `coga init`, scripts run directly outside
the CLI, and `[session] exit = ""`.

On a branch other than the base, Git still lists published ticket paths as
modified against that branch's `HEAD`; "published" there means the remote
has every byte. A clean `git status` under `coga/` is expected only on the
base.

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
   such as new tickets, and changes outside the Coga root never refuse.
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
`coga launch bootstrap/migrate-step-scripts`, a temporary command ticket.
Review the report before running with `-- --apply`. When a branch holds the live ticket, the migration publishes
that state to the base and restores the branch's task and audit-log paths to
their merge-base versions in one atomic push. Reconcile any reported
conflicts, unpublished branch work or different recorded base first.
`-- --path <ticket>` rewrites a ticket in the working tree for manual
recovery; a relative path resolves against the directory `coga` was run
from.

## Format migration bridge

Temporary: simplify/13 added it, and simplify/9 removes it after
**2027-03-09**. It runs once at the start of an outermost ordinary task launch, a
named recurring launch and every recurring sweep (each repo of
`recurring --all`). Bootstrap targets, `--read-only`, prompt reports, nested
launches and the periods a sweep launches skip it.

- **Stale workflows refuse.** Any live ticket whose frozen workflow is
  `stale-workflow` (see above) refuses the whole invocation. The refusal
  names the ref and `coga launch bootstrap/migrate-step-scripts`, and starts
  nothing. That migration can rewrite published branches, so the operator
  runs it.
- **Three local migrations apply automatically.** These are live tickets
  with a removed status (`in_progress`, or `draft` and `paused`;
  [coga/lifecycle](../lifecycle/SKILL.md#status-whether-work-happens))
  and recurring templates whose serviced period is only in the legacy
  `coga/log.md` ledger ([coga/recurring](../recurring/SKILL.md#upgrading-from-the-log-ledger)).
  A sweep runs the packaged `migrate-in-progress`,
  `migrate-removed-statuses` and then `migrate-recurring-state` with
  `--apply` when the repo is active, and continues. Detection reads only
  discovered tickets; once it runs, `migrate-removed-statuses` also
  rewrites parked trees. An inactive repo skips the sweep, including `--force`, and
  names the manual commands. A launch prompts on stderr when stdin is a
  terminal. Declining, closing the prompt or running unattended stops the
  launch and prints the commands.
- **Checkout rules.** Before applying, the checkout must be on the base with
  a clean index and work tree: nothing untracked, and no ignored files under
  `tasks/`, `log/` or `log.md`. With a remote, the local base must equal the
  fetched `<remote>/<base>`. A target reached through a symlink refuses
  before any write. Outside Git the workers apply in place.
- **One publication.** `git/migration-publish` stages exactly the Coga-root
  files the workers changed. Each worker records the original and converted
  bytes in checkout-specific launch scratch. A concurrent launch or sweep
  stops and asks the operator to retry after the migration finishes. The publisher checks the original bytes against
  the base and stages the converted files in a temporary index. It commits `coga: migrate legacy ticket and recurring state` and
  pushes it as an ordinary fast-forward, before any other work. Without a
  remote the commit stays on the local base.
- **Recovery.** On worker failure, the bridge restores each changed file
  to its original bytes, including outside Git. If a file has since
  changed, it reports the path for reconciliation. A rejected push keeps the commit at
  `refs/coga/migration/pending` and also restores, so the next invocation
  detects the legacy state again and produces one fresh commit. Success
  deletes that ref. If the push succeeds and the local ref or index update
  fails, the diagnostic gives the published commit for recovery. If automatic
  recovery fails, reconcile the named files and remove the retained migration
  scratch directory before retrying. Every
  bridge refusal, skip or failure also skips the session
  exit ("Session publish"), so nothing unrelated publishes. A checkout
  refusal that comes before the bridge keeps its existing behavior.

A current-format repo pays one task walk and no Git call.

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
  across branch switches and never reach a code branch; the
  [session publish](#session-publish) publishes them.
- **Session log**: events whose ref has no ticket directory (bootstrap
  targets, `system`) and recurring sweep outcomes go to
  `coga/log/<session-id>.log`, one tracked file per session. The id is
  `<UTC %Y%m%dT%H%M%SZ>-<12 hex>`, so names sort by start and never collide
  across clones. The outermost `coga` process creates it and exports
  `COGA_SESSION_ID` and `COGA_SESSION_ROOT`; nested processes write the same
  file. A process outside the CLI creates an id on its first write. The
  session publish adds session logs by blob, so a user `*.log` ignore rule
  does not hide them.
- **Retired file**: `coga/log.md` is frozen: no command appends to it, and
  `coga init` no longer creates it. `coga launch bootstrap/migrate --
  --apply` keeps each ticket's creation time and each recurring template's
  serviced period from it, best-effort, then deletes it; its committed
  history stays in Git and unpublished lines are lost. Run the migration in
  every checkout, then commit the result. `coga validate` warns
  (`legacy-shared-log`) while the file exists. Until the migration runs, the
  readers below still collate it, the `.gitattributes` scaffold still sets
  `merge=union` on it, and log compaction snapshots it and preserves bytes
  appended before its final read. A base publisher stages its merged lines
  only while the fetched base still has the file, so a migrated base never
  gets it back. If Git refuses a pull over a dirty `coga/log.md`, run the
  migration first, then pull.

Readers collate these files, parsing each on its own. `coga usage`
([coga/usage](../usage/SKILL.md)) and idle detection read every file. `coga show` combines matching session and legacy log lines with the
live ticket’s `events.log`, ordered by timestamp. This includes recurring
sweep outcomes and the recorded history of bootstrap commands. The `coga status` updated
column reads the displayed tickets' logs and `coga/log.md`. Hidden terminal
tickets do not contribute log reads.

Each ticket log has one writer: only one checkout holds a ticket at a time,
so ticket logs are never merged. As a backstop, every publication accounts
for each ticket log the base holds under the tree it touches. A log that
stays must extend the base's bytes. A log that leaves the base (removed,
or an earlier run at a reused recurring path) must occur in the retired log
staged in the same commit, and that retired log must extend the base's copy.
Otherwise the publisher refuses before pushing anything.
