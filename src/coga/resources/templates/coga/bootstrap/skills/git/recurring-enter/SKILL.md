---
name: git/recurring-enter
description: Step-start script for recurring periods; check the disposable checkout is on its base without creating or switching a branch.
---

A workflow that declares `enter: git/recurring-enter` makes Coga run this
skill's `run.py` before each step it starts, like any `enter` script. The
shipped recurring workflows declare it; do not list it as a workflow step.
`coga/git` ("Recurring step scripts") owns the contract.

- It refuses a detached `HEAD` and a `branch:` under `## Dev`: a period runs on
  the base of the checkout the operator prepared, never on a ticket branch.
- On the first step it records `base:` (the current branch) and `remote:`
  (its upstream remote, or `origin`), but only when the current branch is the
  base: `<remote>`'s default branch when the clone records `<remote>/HEAD`,
  otherwise any branch except a `coga/` ticket branch. On later steps it
  refuses a `HEAD` that is not back on `base:`.
- It fetches the base and refuses a local base that has diverged from
  `<remote>/<base>`. A local base that is only behind gets a warning. The
  sweep's preflight refuses a base that is ahead before any period exists.
- Outside a Git work tree, or when the base has no remote, it reports that
  nothing will be published and lets the step start.
