---
name: coga/blockers/remind
description: Re-notify owners about first-class blocked tasks and watermark reminders.
---

# Blocker Reminders

This skill documents the blocker-reminder sweep behind the
`recurring/blocker-reminders` ticket. That ticket's `ticket.py` is the whole job (its `main` runs through
`coga.runner.run_entry`) — no agent, no composed prompt. The sweep
scans unresolved asks on blocked tasks and paused recurring runs, posts
owner reminders, and writes a compact `## Blocker reminders` watermark on
the affected task's blackboard. It never launches or reactivates the task.

Eligibility, recovery guidance and deduplication (the one-attempt watermark)
are owned by the [blocker-reminders template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md);
[coga/notifications/producers](context:coga/notifications/producers) lists
the reminder among Coga's notification producers.

The scanner and watermark writer live in that `ticket.py`. Run it by hand
with `--manual`, using the Python interpreter that runs `coga`:

```sh
python "$(python -c 'from coga.paths import packaged_template_path as p; print(p("recurring", "blocker-reminders", "ticket.py"))')" --manual
```

A repo with a full local definition runs its own
`coga/recurring/blocker-reminders/ticket.py` instead. A manual run writes its
watermarks to local blackboards but never advances a task; running the file
without `--manual` is the scheduled entry and bumps a launched period. The
removed `coga run blocker-reminders` spelling exits 2. A full local fork is a
copy of the whole job directory ([coga/edge-code](context:coga/edge-code)). Blocker creation and resolution
stay owned by `coga block` and `coga unblock`.
