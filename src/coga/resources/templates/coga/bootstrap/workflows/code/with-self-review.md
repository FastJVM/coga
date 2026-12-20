---
name: code/with-self-review
description: Code change with an agent self-QA pass (direct review, fixes committed in place) before the PR is opened, so the human reviewer sees one clean diff. Three agent steps then human PR review.
enter: git/ticket-enter
exit: git/ticket-exit
steps:
  - name: implement
    assignee: agent
    requires: branch
    contexts:
      - coga/steps/code/implement
  - name: self-qa
    assignee: agent
    contexts:
      - coga/steps/code/self-qa
  - name: push-and-open-pr
    run: git/push-and-open-pr
    assignee: agent
    requires: pr
  - name: review
    assignee: owner
    contexts:
      - coga/steps/code/address-pr-comments
---

## open-branch

A ticket frozen with this earlier step predates the step scripts: run
`coga launch bootstrap/migrate-step-scripts -- --path <ticket>`, which drops the
step and adds `enter`/`exit`, then launch again. Current snapshots open the
branch in the `git/ticket-enter` step script. See
[coga/git/step-scripts](../../contexts/coga/git/step-scripts/SKILL.md#branch-step-scripts).

## push-and-open-pr

Run `git/push-and-open-pr` after the implementation and review commits.
The script uses the preparation recorded under `## PR`.

## review

The owner reviews the PR and decides whether to merge. The final bump runs
the `exit` step script, which publishes the finished ticket to the base; the
PR carries no ticket state, so merge it before or after.
The owner can launch an assist to handle requested changes.

## pr

On a frozen ticket with this earlier step name, read `branch:`, `base:` and
`remote:` under `## Dev`; the workflow's `enter` script records them and
switches to the branch. If one is missing or Git refuses, stop. Commit the
code without `coga/tasks/**` or `coga/log/**`. Then run the
local-first `git/push-and-open-pr` step script with the current ticket
environment. It opens or reuses the PR, records the URL and bumps the current
step; the bump's `exit` script publishes the ticket to the base.

## No other-agent code review

This workflow is for teams using one agent. The implementer runs self-review
and the owner reviews the PR before merging.
