---
name: recurring/body
description: Default one-step workflow for a recurring run whose ticket body is its spec; runs in the recurring worktree, whose final push publishes the run (or its removal once done).
enter: git/recurring-enter
exit: git/recurring-exit
steps:
  - name: execute
    contexts:
      - coga/steps/direct/body
    assignee: agent
---

## execute

Runs `direct/body`: the run ticket's body is the spec. Execute the phases
it lays out in order, honoring its own stop/skip rules, keep the blackboard
current, and finish with `coga mark done <slug>` (the body may specify its own
completion command — that command is the instruction). This is the only step,
so there is nothing to bump into.

The run executes in its sweep's temporary worktree, which pushes
everything the run changed to the base when the sweep ends.
`git/recurring-exit` deletes the run once it is done. Do not commit, push or
delete the run ticket yourself, and never edit the template's
`## Recurring` section.

## No other-agent code review

Recurring runs can execute without review. A job that changes
code creates its own branch inside the worktree, opens its pull request
from there, and switches back to the detached `HEAD` before it finishes.
