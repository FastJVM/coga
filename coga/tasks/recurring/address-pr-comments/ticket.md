---
title: Address PR review comments
status: done
owner: nicktoper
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
    skills:
    - direct/body
    assignee: agent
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
the period ticket, so sweeps, named retries, and direct
`coga launch recurring/address-pr-comments` never consult mutable template
dispatch. The runner launches
`bootstrap/address-pr-comments` in-process (honouring the sweep's `--agent`
override and selected queue session conduct), and marks the period task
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
## Dev

base: main
remote: origin


The blackboard is a notepad to be written to often as the human and agent works through a task.

## Run 2026-12-03

Megalaunch launched this period as an agent session, not through the
`delegate:` runner. A nested `coga launch` is not allowed, so the agent ran the
`bootstrap/address-pr-comments` spec inline.

- PR #1319 coga/v1-microkernel-add-coga-fork-to-find-and-copy-pa — no-comments — only Codex review-summary status (no findings)
- PR #1318 coga/v1-microkernel-14-move-skill-management-to-comma — no-comments — only Codex review-summary status (no findings)
- PR #1317 coga/v1-microkernel-13-move-ticket-authoring-to-a-com — no-comments — only Codex review-summary status (no findings)
- PR #1315 coga/stop-shipped-dream-scan-skills-presenting-coga-r — conflicting — left to resolve-conflicts

There were no unresolved threads and no review summaries with a body. The
agent made no pushes and posted no replies.

## Gotchas

- When megalaunch starts a `delegate:` period, it can start a plain agent
  session on the period ticket instead of letting the runner execute the
  delegate. Bypassing the delegate was observed on 2026-12-03.
