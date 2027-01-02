---
name: git/ticket-exit
description: Step-change script for branch workflows; commit and push the code branch without ticket state, return to the base, and publish only the current ticket to it.
---

A workflow that declares `exit: git/ticket-exit` makes Coga run this directory's
`run.py` after every step change: `coga bump` (including the final bump to
`done` and a human rewind), `coga mark done`, `coga mark canceled` and
`coga block`. A `coga launch` agent session ending without a step change
also runs it, so the branch can contain unfinished work.
Do not list it as a workflow step. `coga/git/step-scripts`
("Branch step scripts") owns the contract.

For a completed PR ticket in the detached recurring worktree, see the
[batch publication exception](../../../../contexts/coga/git/step-scripts/SKILL.md#branch-step-scripts).

1. On the recorded ticket branch, it fetches the base and refuses when the
   base's copy of the ticket's `events.log` is not one this checkout
   extends. It then stages everything except `<coga root>/tasks/**` and
   `<coga root>/log/**`, commits
   `<slug>: handoff at <step>` when anything is staged, and pushes the
   branch with upstream set. Ticket state never lands on the code branch.
2. It switches back to the recorded base with the live ticket files and
   pending `<coga root>/log/` files.
3. It fetches the base and builds one commit on `<remote>/<base>` in a
   temporary index holding this task's files and its `events.log` (even when
   ignored), then runs
   `git push <remote> <oid>:<base>`. It fast-forwards the local base when it
   is an ancestor and warns otherwise. Other tickets' files and unpushed
   local base commits are never published. Log accounting
   (`coga/git`, "Logs") refuses before the push.

On the base, or with no branch recorded, it only publishes. The exception is
a record whose `branch:` and `base:` name the same branch: the exit then
commits and pushes code straight to the base, so never record the base as
`branch:`. On any other branch it refuses. It stops at the first Git failure, including a rejected
push, with Git's message and local state intact. The lifecycle write has
already landed locally. The next `exit` republishes the whole task file.
