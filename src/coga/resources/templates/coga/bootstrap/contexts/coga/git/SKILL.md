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
the checkout before switching. [Recurring work](../recurring/SKILL.md#checkout-policy)
is the exception: it always runs in its own temporary linked worktree, never
in the owner's checkout, and uses the
[recurring step scripts](#recurring-step-scripts). The branch step scripts switch between the base and the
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

`git/ticket-enter` records branch, base and remote. `code/peer-review` records
the final reviewed head. `git/push-and-open-pr` records the PR URL. Workflow
gates read branch and PR from this record. If a needed field is missing or
disagrees with Git or GitHub, stop and resolve the discrepancy.

## Branch to merge

Code lives on the ticket branch; the ticket, its `events.log` included, lives
on the base. Commit implementation and review changes without
`coga/tasks/**` or `coga/log/**`, so a PR carries no ticket
state and another ticket's edits never block it. The `exit` script publishes the ticket at every
step change, so `coga status` on a fresh clone of the base shows it current.
Leave edits under `coga/tasks/**` uncommitted. Step exit publishes the
current ticket and its [attachments](#branch-step-scripts). The
[session publisher](#session-publish) handles working edits to other tickets.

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
bumps as its last action. The owner reviews and merges the PR, or the
[`merge-prs`](../../../merge-prs/ticket.md) sweep addresses, verifies, reviews
and merges it while its ticket waits at that gate; the final bump publishes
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

## Branch step scripts

`git/ticket-enter` runs before each step starts. It switches to the recorded
branch and carries the checkout's live ticket, attachments and pending
`coga/log/` files across the switch, including any attachment deletions,
keeping each carried file's [publish base](#session-publish).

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
`coga block` have written the ticket.

In a detached recurring worktree, a completed PR ticket whose recorded
remote and base match the run's publication target stays in that batch.
The exit script returns without committing or pushing. Other detached
checkouts refuse. [Recurring publication](../recurring/SKILL.md#publication)

1. On the ticket branch, it first refuses when the fetched base's copy of
   the ticket's `events.log` is not one this checkout extends
   ([logs](#logs)). It then commits everything except `coga/tasks/**` and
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
in the error to recover. [Ticket-enter script](../../../workflows/_scripts/git/ticket-enter/README.md)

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

Run from a shell (the outermost `coga` process), it also leaves a feature
branch: it passes `--leave` to the `[session] exit` script, which, after a
successful publish on a branch other than the base, switches to the local
base. Every file in the way is dropped only when the local base holds the
same bytes: published Coga state, and any other file already committed to
the base. Untracked files the base lacks stay and travel with the switch.
Staged changes, a change the base lacks, or a local base that missed the
publish refuse with exit 1, name the cause, and switch nothing; the state
stays published. On the base it does not switch. Nested in a launch it never
passes `--leave`, so an agent's `coga sync` keeps it on its ticket branch.
Run `coga launch` (whose `enter` switches back) to resume branch work. A
custom `[session] exit` script must accept `--leave`, even if it ignores it.

This is also the way off a merged or stale ticket branch, one whose commits
`<remote>/<base>` already has. The publish merges the branch's Coga state
with the base's newer copies, as described in
[the remote is the truth](#session-publish), and then switches. When a real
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
`recurring` and all its subcommands, `run recurring-scan`, `init`, `uninstall`,
and `coga sync` with no argument (which runs it itself). [Recurring work](../recurring/SKILL.md#publication)
publishes from its worktree. Even a command rejected during argument
parsing skips session publication. The kernel only runs the script; it does no Git
work.

**What it publishes.** Coga state paths that differ from `HEAD` in
content, mode or type: changed, deleted and untracked files under
`coga/tasks/` (ignore rules honoured, each ticket's `events.log` included
even when ignored; parked directories and group `README.md` files
included) and pending files under `coga/log/`. Never code, `coga.toml`,
`coga.local.toml`, `context.md`, `contexts/`, `workflows/` or
`recurring/`. A path equal to `HEAD` is not a change, so
an untouched old copy of a ticket on an old branch, or a ticket the branch
predates, is never published. Only changed entries are written into the
remote tip's tree. If adding a file would displace a remote-only directory
or one of its parent files, publication refuses and names the displaced paths.
Where Git ignores the executable bit (Windows, or `core.filemode=false`),
a regular file keeps the mode from its publish base.

**The remote is the truth.** Ticket state is pushed to the base as soon as
possible, so the remote is authoritative. With every candidate's blob and
mode read once (the snapshot), the publisher fetches
`+refs/heads/<base>:refs/remotes/<remote>/<base>` and checks each path:

- when the remote lacks a ticket's `ticket.md`, a local edit under that
  directory refuses if `HEAD` has the ticket or the remote holds its
  retired log. This protects tickets created and retired after the branch
  split. A live ticket on the remote takes precedence over an earlier
  retirement at the same path. The message names the retired log when
  present and gives the command to discard the local change. Deletions
  can still publish.
- a log (`events.log`, any file under `coga/log/`) publishes when the
  remote has no copy or its bytes are a prefix of the local ones.
  Otherwise both copies must extend `HEAD`'s copy (empty if absent).
  The publisher keeps the remote log and appends local additions in order,
  skipping each event already added remotely once per matching occurrence.
  A legacy multiline event is matched whole, with its continuation lines.
  A rewritten or truncated shared history refuses, as does a remote log
  without a final newline when merging, or additions whose event
  boundaries would change in the merged log.
- any other path, a deletion included, publishes when the remote still
  has its publish base, the version the working file was derived from.
  When the remote changed it too, the publisher
  tries a three-way merge from the publish base. It does
  so only when the merge-base commit of `HEAD` and the remote tip holds
  the same version, so the remote's copy descends from it, and only for
  regular files on all three sides. A `ticket.md` merges its frontmatter
  field by field: a top-level field changed on one side, or changed alike
  on both, takes that change, and fields added on the remote keep their
  place. Its body merges as text. Ambiguous frontmatter refuses if the
  publisher cannot match the unquoted top-level fields to the YAML keys
  Coga reads. Other files merge as text with `git merge-file`. Publication
  refuses a field changed differently on both sides or a textual conflict.
  A deletion or addition on either side never merges.

The **publish base** defaults to the file's entry at `HEAD`. On a ticket
branch that copy stays frozen while the live ticket advances on the base
branch. When `git/ticket-enter` or `git/ticket-exit` carries files across a
switch, it keeps their previous publish bases. A rebase saves them with
the live files in the recovery commit so that `run.py restore` keeps them
too. A successful session publish records each matching snapshot entry as
its next publish base. This also lets you edit and publish a ticket you
created on the branch.

Records live in `<git dir>/coga-publish-bases.json` per worktree. They
apply while the checkout and the path's `HEAD` entry stay the same. A
code commit can leave the entry unchanged. A manual switch away and back
can restore the stale copy, so the publisher also checks the identity and
modification time of Git's `HEAD` file. Without a matching record it uses
the path's entry at `HEAD`. If you discard a carried file by hand, launch
from the base to carry it again before editing.

A merge publishes the merged bytes and writes them back to the working
file, so the checkout keeps what the remote has. A log that grew during
the publish keeps its new lines after the merged bytes. Log appends and
this rewrite share a per-user lock in the system temp directory, so an
event written during the rewrite is kept too. Any other file
that changed during the publish keeps its own bytes, with a warning.
If local write-back fails after the push, the warning names the file.
The remote has the merge and `coga sync` leaves the branch in place.

Any refusal happens before anything is pushed, names every path, and
changes no local file. On the base, bring the remote version in, reapply
the change and run `coga sync`. On a merged or stale branch the message
gives the [exact commands](#manual-publish-coga-sync). On another feature
branch, save your changes first, move aside untracked files in the way and
restore only the tracked files you saved. Run
`git switch <base> && git merge --ff-only <remote>/<base>`, then reconcile
your changes there and run `coga sync`. Consequences:

- the publisher never pushes commits. A local commit on the base that
  touches Coga state makes `HEAD` differ from the remote, so those paths
  refuse. On the base the refusal names the unpushed commits; push or
  rebase them, then run `coga sync`. Agents leave Coga state uncommitted
  and let the session publish it;
- an edit to a stale ticket copy merges when it does not conflict;
- `coga delete` publishes the removal and the retired log;
- deleting a ticket the branch never had is not a change and is not
  published, so run it on the base;
- a hand edit to `ticket.md` on a `coga/` ticket branch publishes while
  the base still holds the copy this checkout carried or last published.
  A subsequent change from another checkout usually causes a refusal:
  the carried copy is newer than the merge-base commit's, so it cannot
  merge.

**Commit and push.** One commit, `coga: session state`, built in a
temporary index from the remote tip, pushed as `<oid>:refs/heads/<base>`.
A push the remote rejects because the base moved (non-fast-forward, or a
lost ref-lock race) is rebuilt from a fresh fetch and the same snapshot, at
most three attempts in all. Any other rejection, a server hook included,
stops at once. Publishers sharing a Git common dir are serialized by
`<git common dir>/coga-session-publish.lock` (60 s, then fail loud).

**Leaving a feature branch.** Publishing never changes the current branch,
so on a branch other than the base the published paths still differ from
`HEAD`, and Git refuses `git switch <base>` over them. Whenever such paths
remain there, whether this run pushed them or an earlier session did, the
script prints a note with a command that discards them (`git restore` for
tracked paths, `git clean -fx` for new ones) and then switches. `coga sync`
run from a shell does this itself ([manual publish](#manual-publish-coga-sync))
and prints no note.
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

Shipped recurring workflows run in the temporary worktree of their sweep or
named launch ([checkout policy](../recurring/SKILL.md#checkout-policy)),
whose single push publishes the run when the repository's work ends
([publication](../recurring/SKILL.md#publication)). Their step scripts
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

## Format migration bridge

Temporary: simplify/13 added it, and simplify/9 removes it after
**2027-01-31**. It runs once at the start of an outermost ordinary task launch, a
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
  A sweep runs the packaged `migrate-in-progress` and
  `migrate-removed-statuses` with `--apply` when the repo is active, and
  continues. A sweep never reaches `migrate-recurring-state`. If the tree
  being swept contains `coga/log.md`, it refuses first and names
  `coga launch bootstrap/migrate -- --apply`
  ([inactivity](../recurring/scheduling/inactivity/SKILL.md)). Detection reads only
  discovered tickets; once it runs, `migrate-removed-statuses` also
  rewrites parked trees. An inactive repo skips the sweep, including `--force`, and
  names the manual commands. A launch prompts on stderr when stdin is a
  terminal. Declining, closing the prompt or running unattended stops the
  launch and prints the commands.
- **Checkout rules.** Before applying, the checkout must be on the base with
  a clean index and work tree: nothing untracked, and no ignored files under
  `tasks/` or `log/`. With a remote, the local base must equal the
  fetched `<remote>/<base>`. A target reached through a symlink refuses
  before any write. Outside Git the workers apply in place. A recurring
  sweep or named launch runs the bridge inside its
  [temporary worktree](../recurring/SKILL.md#checkout-policy), which is
  already at the fetched base: there it skips these checks and the
  separate publication below, and the worktree's push publishes the
  migrated files with the run.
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
  `coga retire`, recurring cleanup) first moves each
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

Only one checkout holds a ticket at a time. A [session publish](#session-publish)
can still reconcile late appends from a stale checkout. Ticket step exits
account for each ticket log the base holds under the tree they touch. A log that
stays must extend the base's bytes. A log that leaves the base (removed,
or an earlier run at a reused recurring path) must occur in the retired log
staged in the same commit, and that retired log must extend the base's copy.
Otherwise the publisher refuses before pushing anything.
