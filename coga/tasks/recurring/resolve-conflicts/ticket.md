---
title: Resolve PR conflicts
status: done
owner: nicktoper
agent: claude
contexts:
- coga/period-task
delegate: bootstrap/resolve-conflicts
workflow:
  name: recurring/body
  enter: git/recurring-enter
  exit: git/recurring-exit
  steps:
  - name: execute
    skills:
    - direct/body
    assignee: agent
---

## Description

Run the stateless `coga resolve-conflicts` command once a week, after
`branch-sweep` has pruned merged branch residue.

This recurring entry owns only the schedule. The command ticket under
`bootstrap/resolve-conflicts` owns the operation: enumerate open PRs, rebase
conflicting heads onto `origin/main`, resolve semantic conflicts with agent
judgment, verify before an explicit lease-safe force-push, print one line per
PR, and post the final Slack roll-up.

The period ticket freezes the `delegate:` target it uses for sweeps, named
retries, and direct `coga launch recurring/resolve-conflicts`. See
[coga/recurring/delegation](../../bootstrap/contexts/coga/recurring/delegation/SKILL.md)
for preflight, lifecycle transitions, and failure handling.

The replacement intentionally covers **open PRs only**. The removed
`rebase-stale-worktrees` task also found pre-PR branches through worktrees and
ticket `branch:` lines; that extra coverage is deliberately not preserved.
For an on-demand run, call `coga resolve-conflicts` directly instead of forcing
this recurring template.

## Context

<!-- coga:blackboard -->
## Dev

base: main
remote: origin


The blackboard is a notepad to be written to often as the human and agent works through a task.
