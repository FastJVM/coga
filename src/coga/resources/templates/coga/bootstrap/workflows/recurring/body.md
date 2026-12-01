---
name: recurring/body
description: Default one-step workflow for a recurring period whose ticket body is its spec; publishes the period's state to the base at every step change.
enter: git/recurring-enter
exit: git/recurring-exit
steps:
  - name: execute
    skills:
      - direct/body
    assignee: agent
---

## execute

Runs `direct/body`: the period ticket's body is the spec. Execute the phases
it lays out in order, honoring its own stop/skip rules, keep the blackboard
current, and finish with `coga mark done <slug>` (the body may specify its own
completion command — that command is the instruction). This is the only step,
so there is nothing to bump into.

`git/recurring-enter` checks the disposable checkout before the step starts;
`git/recurring-exit` publishes the period ticket and its audit lines to the
base when it finishes. Do not commit or push the period ticket yourself.

## No other-agent code review

Recurring periods run unattended in a disposable checkout. A job that changes
code opens its own branch and pull request from that checkout.
