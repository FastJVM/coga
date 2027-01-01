---
name: coga/git/session-publish
description: How the session exit script publishes ticket state and logs to the base when the outermost coga process ends, what it refuses and how to recover.
---

# Session publish

Step exits publish a ticket while it moves. Everything else a session
leaves — new tickets from `coga create`, events written after a ticket's last
step exit (usage, `script exited`, `coga owner`, Slack, unblock), session
logs, retired logs and hand edits under `coga/tasks/` — is published when
the session ends.

**Who runs it.** When the outermost `coga` process for a Coga root finishes,
`cli.main` runs the `[session] exit` step script once
([configuration](../../configuration/SKILL.md); default `git/session-exit`,
`exit = ""` disables it). It runs after a normal return, an error or an
interrupt, before a supervised parent sees "done". Nested processes (an
agent's `coga bump`, launched scripts, step scripts) share the session and
never publish; the outermost `coga launch` publishes after its usage line.
An outermost `coga megalaunch` also publishes after each queue item that
leaves the queue running. Not run for: help,
`--version`, read-only launches (`status`, `show`, `usage`),
`recurring` and all its subcommands, `run recurring-scan`, `init`, `uninstall`,
and `coga sync` with no argument (which runs it itself). [Recurring work](../../recurring/SKILL.md#publication)
publishes from its worktree. Even a `coga recurring` command rejected
during argument parsing skips session publication. The kernel only runs the script; it does no Git
work.

**What it publishes.** Coga state paths that differ from `HEAD` in
content, mode or type: changed, deleted and untracked files under
`coga/tasks/` (ignore rules honoured, each ticket's `events.log` included
even when ignored; parked directories and group `README.md` files
included) and pending files under `coga/log/`. Never code, `coga.toml`,
`coga.local.toml`, `context.md`, `contexts/`, `workflows/` or
`recurring/`; only [`coga sync` from a shell](#sync-from-a-shell) commits those. A path equal to `HEAD` is not a change, so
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
gives the [exact commands](../step-scripts/SKILL.md#manual-publish-coga-sync). On another feature
branch, save your changes first, move aside untracked files in the way and
restore only the tracked files you saved. Run
`git switch <base> && git merge --ff-only <remote>/<base>`, then reconcile
your changes there and run `coga sync`. Consequences:

- the publisher never pushes existing commits. A local commit on the base that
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
run from a shell switches by itself and prints no note.
[Megalaunch](../../megalaunch/SKILL.md) does this itself from a `coga/*`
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

A `coga` process killed outright (SIGKILL, a closed terminal, a reboot)
publishes nothing and prints no warning. The signs are uncommitted changes to
the ticket in that checkout, and an `events.log` whose last agent `launched`
line has no later `[system]` usage line. Run `coga sync` in that checkout
before continuing the ticket from another clone. If the ticket has already
moved on elsewhere, the sync merges or refuses under the rules above.

On a branch other than the base, Git still lists published ticket paths as
modified against that branch's `HEAD`; "published" there means the remote
has every byte. A clean `git status` under `coga/` is expected only on the
base.

## Sync from a shell

`coga sync` with no argument, run as the outermost process, checks the
checkout before publishing any state. On a detached `HEAD`, with no remote
or no commit yet, it leaves everything local, says why and exits 0.
It refuses with exit 1 and names the paths when Coga state is staged, a
staged version differs from its working file, or an untracked directory is
a nested Git repository. On a feature branch it also refuses if the local
base is missing or checked out in another worktree. These checks leave the
remote unchanged. Automatic publication and nested sync skip these checks
and publish only Coga state.

After the checks, shell sync publishes state and
[handles the other changes](../step-scripts/SKILL.md#manual-publish-coga-sync).
The two commits are separate. A later failure leaves published state on
the base.

- a failed publish, or one with a warning, stops it before any commit;
- sync excludes Coga state from the commit. It selects every other tracked change,
  even one equal to the base's version. For the switch it drops only
  published Coga state and untracked files identical to the base's copy;
- on the base it refuses when local commits are not on the remote, or when
  local edits block the fast-forward, so it never pushes a commit it did not
  make. With nothing to commit it neither fetches nor checks for these;
- a failed commit (a hook, an unfinished merge) leaves the edits in place.
  If a hook changes the set of committed paths, sync stops before switching
  or pushing. Inspect the local commit and the hook before proceeding. A
  rejected push keeps the local commit; run `git pull --rebase`, then
  `git push`.
