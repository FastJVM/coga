---
name: recurring/publish-state
description: An owner retries a failed recurring publication in the original checkout.
exit: git/recurring-publish
steps:
  - name: publish
    assignee: owner
---

## publish

Fix the Git error on the blackboard and run `coga sync <this-ticket>` in
the original checkout. A successful retry removes this local ticket.

## No other-agent code review

This workflow retries template state and run removals with their retired
logs. It produces no code.
