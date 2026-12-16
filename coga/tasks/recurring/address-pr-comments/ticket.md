---
title: Address PR review comments
status: active
owner: nicktoper
created: 2026-12-16 09:39
agent: claude
contexts:
- coga/period-task
delegate: bootstrap/address-pr-comments
workflow:
  name: recurring/body
  enter: git/recurring-enter
  exit: git/recurring-exit
  steps:
  - name: execute
    contexts:
    - coga/steps/direct/body
    assignee: agent
step: 1 (execute)
---

## Description

Run the stateless `coga address-pr-comments` command once a day, so review
comments on open PRs are addressed within a day of the next attended sweep
instead of waiting for someone to launch one ticket's `review` step by hand.

This recurring entry owns only the schedule. The command ticket under
`bootstrap/address-pr-comments` owns the operation: enumerate open PRs
targeting `main`, read each one's unresolved inline threads and unanswered
top-level comments from any author, apply the requested fixes on the PR
branch, verify, push under an exact lease, reply on the thread with the
marker that keeps the next day's sweep from answering itself, print one line
per PR, and post the final Slack roll-up. It never merges, never resolves a
thread, and never advances the PR's owning ticket; the human still owns the
review gate.

The `delegate:` field above is the whole delegation. Creation freezes it into
the run ticket, so sweeps, named retries, and direct
`coga launch recurring/address-pr-comments` never consult mutable template
dispatch. The runner launches
`bootstrap/address-pr-comments` in-process (honouring the sweep's `--agent`
override and selected queue session conduct), and marks the run
`done` after the delegated command emits its scoped completion sentinel.
How a delegated period is preflighted, started locally, completed on the done
signal, and kept for retry after a failed run is part of the `delegate`
contract in the `coga/recurring/delegation` context, shared with
`recurring/resolve-conflicts`.

Because the delegated run is an agent launch, a cron-driven headless
`coga recurring` skips this template with a warning. It runs under an attended
sweep or an explicit `coga recurring launch address-pr-comments`, and every
attended sweep on a new day opens one agent session that inspects every open
PR. That cost was accepted when the template was authored. This template
intentionally covers **open PRs only**; rebasing a conflicting PR stays with
`resolve-conflicts`. For an on-demand run, or to scope one PR, call
`coga address-pr-comments [PR]` directly instead of forcing this recurring
template.

## Context

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

base: main
remote: origin
