---
title: issue-inbox-slack
status: blocked
owner: zach
agent: claude
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
  - name: peer-review
    assignee: other-agent
  - name: open-pr
    assignee: agent
  - name: review
    assignee: owner
step: 1 (implement)
---

## Description

Enrich Relay's existing Slack posts into an inbox: panics carry the blocker reason and required action, dones carry the outcome — readable without opening a terminal.
Every post links the next step: the relay command to run or a link to the ticket file.
Webhook-only; no Slack app, no buttons, no server.

## Context

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

---

## Blockers

- [ ] [2026-12-10 16:05] [system] id=20261210T160538 migrated from paused
