---
name: recurring/body
description: Default one-step workflow for a recurring run whose ticket body is its spec; publishes the run (or its removal once done) to the base at every step change.
enter: git/recurring-enter
exit: git/recurring-exit
steps:
  - name: execute
    skills:
      - direct/body
    assignee: agent
---

## execute

Runs `direct/body`: the run ticket's body is the spec. Execute the phases
it lays out in order, honoring its own stop/skip rules, keep the blackboard
current, and finish with `coga mark done <slug>` (the body may specify its own
completion command — that command is the instruction). This is the only step,
so there is nothing to bump into.

`git/recurring-enter` checks the disposable checkout before the step starts;
`git/recurring-exit` publishes the run ticket and its audit lines to the base
at every step change; once the run is done it publishes the removal and
deletes the run. Do not commit, push or delete the run ticket yourself, and
never edit the template's `## Recurring` section.

## No other-agent code review

Recurring runs execute without review in a disposable checkout. A job that changes
code opens its own branch and pull request from that checkout.
