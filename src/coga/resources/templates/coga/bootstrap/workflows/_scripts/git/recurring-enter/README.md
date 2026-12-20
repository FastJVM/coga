---
name: git/recurring-enter
description: Step-start script for recurring periods; refuses a recorded ticket branch and otherwise lets the step start in the recurring worktree.
---

A workflow that declares `enter: git/recurring-enter` makes Coga run this
directory's `run.py` before each step it starts, like any `enter` script. The
shipped recurring workflows declare it; do not list it as a workflow step.
`coga/git/step-scripts` ("Recurring step scripts") owns the contract.

A recurring period runs in the temporary worktree of its sweep or named
launch, which publishes it when it ends, so the script fetches, records and
publishes nothing. It refuses a `branch:` under `## Dev`: a period never runs
on a ticket branch.
