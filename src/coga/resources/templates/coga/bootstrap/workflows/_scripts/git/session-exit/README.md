---
name: git/session-exit
description: Session-end script — publish every unpublished Coga state path (ticket files, ticket logs, session and retired logs) as one commit on the base, never code.
---

`[session] exit` in `coga.toml` names this script by default. The outermost
`coga` process for a repository runs its `run.py` once when it finishes, and
`coga sync` with no argument runs it on demand. Do not list it as a workflow
step. `coga/git` ("Session publish") owns the contract.

1. It lists the Coga state paths that differ from `HEAD`: changed, deleted
   and untracked files under `<coga root>/tasks/` (every `events.log`
   included even when ignored) and pending files under `<coga root>/log/`.
   With none, it stops without another Git call.
2. It snapshots them, drops those the remote base already has, fetches
   `<remote>/<base>` and checks them against the tip. A path of a ticket
   the tip has retired refuses. A log publishes when the tip's bytes are a
   prefix of the local ones, or as the tip's copy plus the local new lines
   when both extend `HEAD`'s copy without sharing a new line. Any other path
   publishes when the tip still has `HEAD`'s version, or as a clean
   three-way merge with it (`ticket.md` frontmatter field by field). A
   merge is written back to the working file. A conflict refuses by name
   and pushes nothing.
3. It writes only those entries into a temporary index read from the tip,
   commits `coga: session state` and pushes `<oid>:<base>`, rebuilding from
   a fresh fetch after a non-fast-forward rejection (three attempts).
4. It catches the local base up without rewriting working files, and warns
   when it cannot. On another branch the published paths still differ from
   `HEAD` and block `git switch <base>`; a note gives the command that
   discards them.
5. With `--leave` (passed only by `coga sync` run from a shell), it then
   switches a feature branch to the local base instead of printing that
   note. It drops only files the local base holds byte for byte, and
   refuses with exit 1, naming the paths, over staged changes, a change the
   base lacks, or a failed catch-up.

Outside a Git work tree it does nothing. With no commit or no remote it says
the state is unpublished and exits 0. A failure exits non-zero with
`session-exit: <cause>; state left unpublished — run \`coga sync\` to retry`.
