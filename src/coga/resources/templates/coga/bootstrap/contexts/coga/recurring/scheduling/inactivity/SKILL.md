---
name: coga/recurring/scheduling/inactivity
description: Repo inactivity — the local ticket-activity gate on recurring sweeps.
---

# Inactivity

`[recurring].idle_days` sets the number of calendar days after which ordinary
recurring templates are skipped. Zero disables the gate. Activity is read from
every local log file (ticket, retired and shared logs), excluding recurring and autofix ticket entries. Templates
that declare `run_when_inactive: true` may still run. A forced sweep bypasses
this gate.

The [autofix](../../autofix/SKILL.md) job is an ordinary template: an
inactive repo skips it like any other. Its drafts under `autofix/` do not
count as activity, so the job cannot keep an idle repo active.
