---
name: git/session-exit
description: Session-end script — publish every unpublished Coga state path (ticket files, ticket logs, session and retired logs) as one commit on the base; `coga sync` from a shell then commits every other change.
---

`[session] exit` in `coga.toml` names this script by default. The outermost
`coga` process for a repository runs its `run.py` once when it finishes, and
`coga sync` with no argument runs it on demand. Do not list it as a workflow
step. `coga/git/session-publish` owns the contract.

Only a shell sync passes `--leave`. It first checks the branch and index.
For example, staged Coga state or a detached `HEAD` stops the run before
any state reaches the remote.

1. It lists the Coga state paths that differ from `HEAD`: changed, deleted
   and untracked files under `<coga root>/tasks/` (every `events.log`
   included even when ignored) and pending files under `<coga root>/log/`.
   With none, it stops without another Git call.
2. It snapshots them, drops those the remote base already has, fetches
   `<remote>/<base>` and checks them against the tip. A path of a ticket
   the tip has retired refuses. A log publishes when the tip's bytes are a
   prefix of the local ones, or as the tip's copy plus the local new lines
   missing there when both extend `HEAD`'s copy. Any other path
   publishes when the tip still has its publish base
   (`git/_lib/publish_base.py`): `HEAD`'s version, or the one a carry or an
   earlier publish recorded in this checkout while the path's `HEAD` entry
   stayed the same. Otherwise it publishes as a clean three-way merge with
   that base (`ticket.md` frontmatter field by field), provided the
   merge-base commit holds the same version. A
   merge is written back to the working file. A conflict refuses by name
   and pushes nothing. On a feature branch the refusal explains how to
   return to the base.
3. It writes only those entries into a temporary index read from the tip,
   commits `coga: session state` and pushes `<oid>:<base>`, rebuilding from
   a fresh fetch after a non-fast-forward rejection (three attempts).
4. It catches the local base up without rewriting working files, and warns
   when it cannot, and records what it pushed as each path's new publish
   base. On another branch the published paths still differ from
   `HEAD` and block `git switch <base>`; a note gives the command that
   discards them.
5. With `--leave` (passed only by `coga sync` run from a shell), a clean
   publish is followed by `sync_checkout.py`: it commits every other
   uncommitted change on the current branch. On a feature branch it keeps
   the commit local and switches to the local base. On the base it
   fast-forwards first, then pushes the commit. It lists the committed paths
   and exits 1 on a failure. A failed check after committing keeps the commit
   local for inspection.

Outside a Git work tree it does nothing. With no commit or no remote it says
the state is unpublished and exits 0. A failure exits non-zero with
`session-exit: <cause>; state left unpublished — run \`coga sync\` to retry`.
