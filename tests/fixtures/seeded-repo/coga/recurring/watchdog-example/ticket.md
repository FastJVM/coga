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

This example has an open (paused) run left from an earlier version's watchdog.
A sweep skips the template, notifies, and logs `skipped (open run (paused))`
until a human finishes the run (`coga launch recurring/watchdog-example`) or
deletes it.

## Recurring

serviced_period: 2026-W31
