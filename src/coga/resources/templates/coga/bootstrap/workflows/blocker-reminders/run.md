---
name: blocker-reminders/run
description: One-step lifecycle for the blocker-reminders recurring task's deterministic half.
enter: git/recurring-enter
exit: git/recurring-exit
steps:
  - name: remind
    assignee: agent
---

## remind

Script-backed recurring task. `coga launch` runs the run ticket's reserved
`ticket.py`, which scans blocked tasks with open asks,
posts owner reminders for unresolved blockers without a matching
`## Blocker reminders` watermark, and records that watermark on the task.
The scan leaves lifecycle state untouched; eligibility, recovery guidance
and the one-attempt watermark are owned by the
[blocker-reminders template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md).

To run the scan by hand, use `--manual` with the Python interpreter that runs
`coga`. A manual run writes its watermarks to local blackboards but never
advances a task:

```sh
python "$(python -c 'from coga.paths import packaged_template_path as p; print(p("recurring", "blocker-reminders", "ticket.py"))')" --manual
```

A repo with a full local definition runs its own
`coga/recurring/blocker-reminders/ticket.py` instead.

## No other-agent code review

This is the one-step lifecycle of a recurring task's deterministic
half. It produces no code, so no `other-agent` step reviews it.
