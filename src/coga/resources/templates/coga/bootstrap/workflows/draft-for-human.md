---
name: draft-for-human
description: Agent drafts support material; human finishes and owns the result when taste or judgment decides the outcome.
steps:
  - name: agent-produces
    assignee: agent
  - name: human-owns-and-finishes
    assignee: owner
  - name: report-to-coga
    assignee: agent
---

## agent-produces

Draft the deliverable as useful input for the human. Make the output easy to
inspect and edit, and call out assumptions or weak spots rather than hiding
them.

## human-owns-and-finishes

The human edits the agent output to the required quality bar, makes the final
judgment calls, and owns the result. The agent's draft is support material, not
the delivered work.

## report-to-coga

Record what was produced, what the human changed or decided, and where the final
artifact landed. If the result is compact, include it inline; if it is large,
record the path or link.

## open-pr

Read the branch, base and remote from `## Dev` and confirm the checkout is on
that branch. Stop if a field is missing or Git refuses. Commit the deliverable
separately from ticket files and logs. Run the local-first `git/push-and-open-pr`
step script with the current ticket environment. It records the PR and bumps
the step.

## No other-agent code review

The agent drafts support material that the human finishes and owns; it
ships no code, so no `other-agent` step reviews it. Code changes belong on
a `code/*` workflow.
