---
name: git/ticket-enter
description: Enter the ticket branch with the ticket files and logs. Run `run.py rebase` to rebase the branch onto its base.
---

A workflow that declares `enter: git/ticket-enter` makes Coga run this
directory's `run.py` (no argument) before each step it starts: the first step of
a launch, each step the supervisor chains, and each megalaunch step. Do not
list it as a workflow step. See `coga/git/step-scripts` ("Branch step scripts").

- With a `branch:` recorded under `## Dev`, it switches there (tracking
  `<remote>/<branch>` when only the remote ref exists). Already on it, it
  checks the committed ticket layout. It refuses a detached `HEAD`, an incomplete record, a
  missing branch and diverged local and remote tips.
- Without one, it creates `coga/<slug-part>` (a suffixed name when taken)
  from the current `HEAD` and records `branch`, `base` (the current branch)
  and `remote` (its upstream remote, or `origin`). It refuses when the
  current branch is another ticket's `coga/*` branch, so a ticket never
  stacks on unrelated work.
- The live ticket files (`events.log` included) and pending `coga/log/`
  files accompany the switch, each keeping the publish base the session
  publish compares the remote against (`coga/git`, "Session publish"). Git
  names any other modified file that blocks the switch, and the script
  suggests `coga sync`.

## Rebase onto the base

Run the local or packaged `git/ticket-enter/run.py rebase` from the repository
root with the ticket environment. The script fetches and saves the exact live
ticket, attachments, and logs in Git before clearing the carried changes. After
rebasing onto `<remote>/<base>` it restores the snapshot, including untracked
attachments and deletions, then removes only its own recovery ref. The
recovery commit records each non-log file's publish base in its message.
Both a clean rebase and `run.py restore` keep that base even when the
rebase brings a newer ticket copy into `HEAD`.
Rebase even when the branch is already pushed. Do not merge the old tip
back in to keep the push a fast-forward because a later rebase would replay
those commits. See [the exit script's lease and reflog check](../../../../contexts/coga/git/step-scripts/SKILL.md#branch-step-scripts).
The restore handles file and directory changes at carried paths. If an
unrelated file or link blocks a replacement, the restore stops and keeps
the recovery ref.

If rebase fails, finish or abort it and return to the recorded ticket branch.
Run `run.py restore <ref>` with the same ticket environment and the exact
`refs/coga/rebase/…` identifier printed in the error. The restore replaces the
carried files with the saved versions and removes the ref on success. To
inspect the snapshot first, run `git ls-tree -r <ref>` or
`git show <ref>:<path>`.
