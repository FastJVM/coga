---
name: coga/recurring/scheduling/inactivity
description: Repo inactivity — the local ticket-activity gate on recurring sweeps.
---

# Inactivity

`[recurring].idle_days` sets the number of calendar days after which ordinary
recurring templates are skipped. Zero disables the gate. Activity is read from
ticket, retired and session logs, excluding recurring and autofix ticket
entries. A repo with no such activity is inactive since "never": recurring
jobs alone never make a repo active, while opening or launching any ordinary
ticket writes an event that does. `coga init` records one, so a new repo
starts active. Templates that declare `run_when_inactive: true` may still run.
A forced sweep bypasses this gate. If an activity log cannot be read, the
sweep reports the error and treats the repo as active.

The gate never reads the retired shared log `coga/log.md`, so history kept
only there would look like no activity. While that file exists every
`coga recurring` sweep, `--force` included, refuses before any work and names
`coga launch bootstrap/migrate -- --apply`. The migration keeps only
`created:` dates and serviced periods from that log, so a repo whose only
activity was in it reads as inactive afterwards until someone works on it.

The [autofix](../../autofix/SKILL.md) job is an ordinary template: an
inactive repo skips it like any other. Its drafts under `autofix/` do not
count as activity, so the job cannot keep an idle repo active.
