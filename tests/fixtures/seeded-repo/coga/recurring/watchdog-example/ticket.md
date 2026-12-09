---
schedule: "0 9 * * 1"
title: Watchdog recovery example
owner: marc
agent: claude
workflow: direct/body
---

## Description

Demonstrate recovery of an interrupted recurring run. Preserve its findings
and finish the recorded step when explicitly resumed.

<!-- coga:blackboard -->

The open run is blocked after a watchdog timeout. Answer its ask with
`coga unblock recurring/watchdog-example --answer "..."` before resuming it.

## Recurring

serviced_period: 2026-W31
