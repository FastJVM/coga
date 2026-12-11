---
name: git/recurring-exit
description: Step-change script for recurring runs — publish only the run ticket (or its removal once done) and its logs to the base, never code; also the runner's template-state publisher.
---

A workflow that declares `exit: git/recurring-exit` makes Coga run this
directory's `run.py` after every step change: `coga bump`, `coga mark done`,
`coga mark canceled`, `coga block`, and the recurring runner's completion of
a delegated run. Do not list it as a workflow step. `coga/git`
("Recurring step scripts") owns the contract.

1. It fetches `<remote>/<base>` from `## Dev` (or the current branch and its
   remote when nothing is recorded) and builds one commit on it in a
   temporary index: the run's task files with their `events.log` files, or,
   when the run is `done`, their recursive removal plus the retired logs the
   deletion will produce, and `log.md` as the base's log plus this run's
   local lines it lacks. It changes no local file and pushes `<oid>:<base>`.
2. Only after that push succeeds does it delete a `done` run from the working
   tree, retiring its logs to exactly the published bytes. It fast-forwards the local base when it is an ancestor and warns
   otherwise. Other tickets' files and unpushed local base commits are never
   published.

`run.py publish-state --state <name>... --remove <run-leaf>... --log-ref <ref>...`
is the recurring runner's own publication, once per sweep or named launch:
template state files (the remote's text above each fence plus the local
blackboard region), removals of leftovers the sweep deleted with their
retired logs, and every local `log.md` line for the given refs, each exactly
once. Every publication follows the log accounting in `coga/git` ("Logs")
and refuses before pushing.

It never commits, pushes or switches code; a job that changes code opens its
own branch and pull request. It refuses a `branch:` under `## Dev`. Outside a
Git work tree, or when the base has no remote, it publishes nothing and says
so (a `done` run is still deleted). It stops at the first Git failure, a
rejected push included, with Git's message and local state intact; the step
change has already landed locally, and `coga sync <ref>` retries it.
