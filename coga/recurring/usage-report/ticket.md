---
schedule: "0 8 * * 1"
schedule_comment: "Every Monday at 8am - post last week's agent token usage"
title: "Agent usage report"
# The reserved `ticket.py` sibling is this task's deterministic half: `coga
# launch` runs it directly, with no agent and no composed prompt. The one-step
# workflow keeps the period task's lifecycle and skill contract legible.
workflow: usage-report/post
---

## Description

Post one Slack message saying how many tokens this repo's Coga-launched agent
sessions consumed last week.

The report uses the same event logs as `coga usage`. It posts weekly to
the **important** route so the team can spot changes in consumption.

Once a week this recurring task's `ticket.py` runs `report.py` beside it,
which:

1. takes the last completed ISO week — previous Monday 00:00 to this Monday
   00:00, a half-open `[since, until)` window in UTC — and rolls the usage
   records for that window up with `coga.usage.rollup`,
2. renders a header naming the configured user (`cfg.current_user`, omitted
   when empty), total tokens followed by its non-cache-read (input + cache
   write + output) and cache-read amounts, session count, the four token
   categories, a `By agent:` split and a `By model:` split in which
   `(unknown)` and `<synthetic>` are rows of their own, a `By user:` split
   (four categories and a total per person, then per agent/model pair under
   that person), and the count of `usage_status: unknown` sessions stated as
   a floor,
3. reads the generated period ticket's owner (falling back to
   `cfg.current_user` when absent) and passes it to `coga.notification.post`
   with `important=True, fatal=False`. The shared
   [notification prefix](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/SKILL.md#pinging-the-owner)
   identifies the reporting repo and pings a mapped owner; an unmapped owner
   keeps the plain-name fallback. It posts once — a delivery miss is reported
   and the period still closes — and completes its own step with `coga bump`.

The report depends on the event logs and the window, so it keeps no
cursor and declares no `state_keys:`. A missed or lost week is recovered by
rendering it ad hoc and reposting by hand:

    python coga/recurring/usage-report/report.py --since 2026-08-31 --until 2026-09-07
    coga slack --task <slug> --message "$(python coga/recurring/usage-report/report.py --since … --until …)"

It reports token counts only: no dollar figures and no plan comparison. The
header names the configured user who runs the job; the `By user:` split names
the person each usage record is attributed to, with `(unattributed)` for
records written before they carried a user.

<!-- coga:blackboard -->

This blackboard persists across every run of this recurring task. The report
keeps no durable state here — every run's output is the one Slack message it
posts, and `coga recurring` keeps the serviced period (weekly key `YYYY-Www`)
in this blackboard's `## Recurring` section once the first run has fired.

## Recurring

serviced_period: 2026-W52
