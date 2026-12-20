---
name: code/agent-merge
description: Code change implemented by the main agent, reviewed by its configured peer, then published and merged by the main agent with no owner gate. The owner audits after the merge and can revert.
enter: git/ticket-enter
exit: git/ticket-exit
steps:
  - name: implement
    assignee: agent
    requires: branch
    contexts:
      - coga/steps/code/implement
  - name: peer-review
    assignee: other-agent
    contexts:
      - coga/steps/code/peer-review
  - name: push-and-open-pr
    run: git/push-and-open-pr
    assignee: agent
    requires: pr
  - name: merge
    assignee: agent
    run: code/merge-pr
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

## merge

The merge script verifies the peer-reviewed head, pushes it, waits for checks
and merges that exact head. Its final bump publishes the finished ticket to
the base. The owner audits the merged PR.

## open-pr

On a frozen ticket with this earlier step name, read `branch:`, `base:` and
`remote:` under `## Dev`; the workflow's `enter` script records them and
switches to the branch. If one is missing or Git refuses, stop. Commit the
code without `coga/tasks/**` or `coga/log/**`. Then run the
local-first `git/push-and-open-pr` step script with the current ticket
environment. It opens or reuses the PR, records the URL and bumps the current
step; the bump's `exit` script publishes the ticket to the base.

## peer-review

In the review receipt, record the actual reviewer and disclose any overlap with
the implementation session.
