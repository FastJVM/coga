---
name: git/recurring-exit
description: Step-change script for recurring runs — deletes a finished run so the recurring worktree's final push publishes its removal; never commits or pushes.
---

A workflow that declares `exit: git/recurring-exit` makes Coga run this
directory's `run.py` after every step change: `coga bump`, `coga mark done`,
`coga mark canceled`, `coga block`, and the recurring runner's completion of
a delegated run. Do not list it as a workflow step. `coga/git/step-scripts`
("Recurring step scripts") owns the contract.

When the run is `done`, it deletes the run from the working tree as
`coga delete` would, retiring its `events.log` files to `coga/log/retired/`.
Otherwise it does nothing. It never commits, pushes or switches branches:
the recurring worktree's final push publishes the run, its removal and
everything else the jobs changed.
