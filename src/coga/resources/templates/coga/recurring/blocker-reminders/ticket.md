---
schedule: "0 10 * * *"
schedule_comment: "Every day at 10am - remind owners about unresolved blocker asks"
title: "Blocker reminders"
# The reserved `ticket.py` sibling is this task's deterministic half: `coga
# launch` runs it directly, with no agent and no composed prompt. The one-step
# workflow keeps the period task's lifecycle and step contract legible.
workflow: blocker-reminders/run
---

## Description

Remind owners about tasks stopped by `coga block`.

Agents stop through `coga block`, which appends an unresolved ask under
`## Blockers` and moves the ticket to `status: blocked`. The human answer
handshake stays command-owned: run `coga unblock <slug> --answer "..."`, then
launch or megalaunch can resume the task from the files.

Once a day this recurring task's `ticket.py`, a frozen copy of the job, runs.
It finds unresolved asks on
blocked tasks, posts an owner reminder, and
records a watermark on the affected task's blackboard. A hand run of
`python ticket.py --manual` reports without advancing a task.
A full local fork is a copy of this whole directory
([coga/edge-code](context:coga/edge-code)).

The reminder does not launch or unblock work. A run the recurring runner
blocked is an ordinary blocked task.

### One attempt per blocker

`scan_blocker_reminders` includes `status: blocked` tasks that still have
unresolved `## Blockers` asks. Other statuses are excluded, and the reminder
leaves status and scheduling untouched.

Every reminder, a runner-blocked run's included, points to
`coga unblock <slug> --answer "..."`.

`remind_blocked_tasks` posts one reminder per unresolved blocker, then
`record_reminder` appends a `- <fingerprint> last_reminded: <stamp>` line
under `## Blocker reminders` on the task's blackboard. The fingerprint is a
**permanent dedup key, not a cooldown**: a watermarked blocker is never
reminded again.

The post uses the default `fatal=True`, so the watermark is written only after
`post` returns:

- a delivered post, or a post that returned without delivering because no
  channel is selected or Slack is disabled, burns the one attempt — the
  blocker can be watermarked with nobody told;
- a delivery failure or unresolved webhook exits the run before the
  watermark, and the runner blocks the run. Later sweeps skip this job until
  the owner answers that run with `coga unblock` and relaunches it, or deletes
  it with `coga delete recurring/blocker-reminders`; the next run then retries
  the blocker.

A sweep printing `no unresolved blockers to remind` may mean every open ask is
already watermarked; read the eligible tasks, not the exit line. Re-reminding
on an interval, or watermarking only confirmed deliveries, would be a behavior
change.

<!-- coga:blackboard -->

This blackboard persists across every run of this recurring task. Reminder
deduplication state is deliberately not stored here; each blocked task carries
its own `## Blocker reminders` watermark.
