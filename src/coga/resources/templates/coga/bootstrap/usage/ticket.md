---
title: Report agent usage
---

## Description

`coga usage` is a default alias to `launch --read-only bootstrap/usage --`.
Launch executes the sibling `ticket.py` with trailing arguments, including
`--help`. This command has no agent phase, workflow, task or blackboard.

Group recorded sessions by task, model, agent, step or user. Date bounds filter session timestamps, and the task and user filters match exactly; records without a user are `(unattributed)`. Text and JSON use the shared usage reader and rollup, preserving deduplication and unknown sessions. Invalid grouping or dates exit 2.

Successful reports exit 0; argument and configuration errors exit 2. The
read-only invocation needs existing valid configuration, but no configured
user, agent, TTY or network. Streams pass through; aliases announce their
expansion on stderr. The effects boundary belongs to
[coga/launch](context:coga/launch); report behavior belongs here and in
`ticket.py`. Copy this entire directory to `coga/bootstrap/usage/` to
customize the report locally. A local definition wins over the wheel and
stops receiving upstream changes until removed or reconciled by its owner.
Shared core APIs remain imports; no report imports another report.

## Context

Related operator guidance: [coga/usage](context:coga/usage).
