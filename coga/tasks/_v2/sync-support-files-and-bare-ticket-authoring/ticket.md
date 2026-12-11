---
title: Sync support files and bare-ticket authoring edits across checkouts
status: active
owner: nicktoper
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



## Context

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.
