---
name: git/recurring-exit
description: Step-change script for recurring periods; publish only the period ticket and its audit lines to the base, never code.
---

A workflow that declares `exit: git/recurring-exit` makes Coga run this
skill's `run.py` after every step change: `coga bump`, `coga mark done`,
`coga mark canceled`, `coga block`, and the recurring runner's completion of
a delegated period. Do not list it as a workflow step. `coga/git`
("Recurring step scripts") owns the contract.

1. It fetches `<remote>/<base>` from `## Dev` (or the current branch and its
   remote when nothing is recorded) and builds one commit on it in a
   temporary index: the period's task files and `log.md` as the base's log
   plus this period's local lines it lacks, serviced-period ledger lines
   included. It pushes `<oid>:<base>`.
2. It fast-forwards the local base when it is an ancestor and warns
   otherwise. Other tickets' files and unpushed local base commits are never
   published.

It never commits, pushes or switches code; a job that changes code opens its
own branch and pull request. It refuses a `branch:` under `## Dev`. Outside a
Git work tree, or when the base has no remote, it publishes nothing and says
so. It stops at the first Git failure, a rejected push included, with Git's
message and local state intact; the step change has already landed locally.
