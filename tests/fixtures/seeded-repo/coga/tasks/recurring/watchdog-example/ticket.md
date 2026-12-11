---
title: Watchdog recovery example
status: blocked
owner: marc
agent: claude
workflow:
  name: direct/body
  steps:
  - name: execute
    contexts:
    - coga/steps/direct/body
    assignee: agent
step: 1 (execute)
---

## Description

Demonstrate recovery of an interrupted recurring run. Preserve its findings
and finish the recorded step when explicitly resumed.

## Context

The watchdog hold is identified by its system actor in the repo audit log.
An ordinary scan must retain this period even after the next weekly firing.

<!-- coga:blackboard -->

## Findings

The scan completed before the timeout. These findings still need disposition;
resume this step or route them into a durable follow-up before closing the run.

## Blockers

- [ ] [2026-07-27 10:00] [system:watchdog] id=watchdog The run timed out before signalling done; resume the step or route the findings into a follow-up.
