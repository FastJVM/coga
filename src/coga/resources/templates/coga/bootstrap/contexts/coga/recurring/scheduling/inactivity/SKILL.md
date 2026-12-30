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
ticket writes an event that does. `coga init` in an
empty repo records one with its onboarding ticket, so that repo starts
active. In an existing project init records none, and the repo reads as
inactive until its first ordinary ticket event. One exception: when a `coga`
command crashes, Coga logs the crash under the ref `coga`, which counts as
activity even if a recurring sweep ran the command.
Templates that declare `run_when_inactive: true` may still run.
A forced sweep bypasses this gate. If a discovered activity log cannot be
read or decoded as UTF-8, the check reports the error and treats the repo
as active, even if other logs show only old activity.

Git commits do not count as activity. Coga's own ticket-state and
session-state commits land in the same history, so the Git log cannot show
whether someone is working on the repo. A repo worked on only outside Coga
therefore reads as inactive until a ticket is opened or launched.

The gate never reads the retired shared log `coga/log.md`, so history kept
only there would look like no activity. Every sweep, including `--force`,
refuses before scheduling if the file exists in the tree being swept.
In Git this is the [fetched base](../../SKILL.md#checkout-policy). A local
copy or deletion in the invoking checkout has no effect. Outside Git the
check runs in place.

Run `coga launch bootstrap/migrate -- --apply` and, in Git, commit and push
the migration to the base branch before retrying. The migration keeps only
`created:` dates and serviced periods from that log, so a repo whose only
activity was in it reads as inactive afterwards until someone works on it.

The [autofix](../../autofix/SKILL.md) job is an ordinary template: an
inactive repo skips it like any other. Its drafts under `autofix/` do not
count as activity, so the job cannot keep an idle repo active.
