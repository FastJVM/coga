---
title: Run the work queue
---

## Description

Stateless script command for `coga megalaunch` and `coga pick`. The sibling
`ticket.py` is the complete queue policy.
No task or agent session is created for the command itself.

[coga/megalaunch](context:coga/megalaunch) owns selection, service order,
passes, dependency drain, recovery, time budgets, liveness, gates, summary and exit behavior.
[coga/script-tickets](context:coga/script-tickets) owns invocation, help,
streams and interrupt handling. Queued work remains agent-only. Shared claim,
held-child release and admission transactions cannot be replaced by policy.

For a complete local fork, copy this whole directory as specified by
[coga/edge-code](context:coga/edge-code).
