---
name: coga/git/session-publish
description: How the session exit script publishes ticket state and logs to the base when the outermost coga process ends, what it refuses and how to recover.
---

# Session publish

## Session publish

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
An outermost `coga megalaunch` also publishes after each queue item. Not run for: help,
`--version`, read-only launches (`status`, `show`, `usage`),
`recurring` and all its subcommands, `run recurring-scan`, `init`, `uninstall`,
and `coga sync` with no argument (which runs it itself). [Recurring work](../../recurring/SKILL.md#publication)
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

- the publisher never pushes commits. A local commit on the base that
  touches Coga state makes `HEAD` differ from the remote, so those paths
  refuse. On the base the refusal names the unpushed commits; push or
  rebase them, then run `coga sync`. Agents leave Coga state uncommitted
  and let the session publish it;
- an edit to a stale ticket copy refuses;
- `coga delete` publishes the removal and the retired log;
- deleting a ticket the branch never had is not a change and is not
  published, so run it on the base;
- a hand edit to `ticket.md` on a `coga/` ticket branch after the final
  step exit refuses, because `HEAD`'s copy is stale there by design.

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
run from a shell does this itself ([manual publish](../step-scripts/SKILL.md#manual-publish-coga-sync))
and prints no note.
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

On a branch other than the base, Git still lists published ticket paths as
modified against that branch's `HEAD`; "published" there means the remote
has every byte. A clean `git status` under `coga/` is expected only on the
base.
