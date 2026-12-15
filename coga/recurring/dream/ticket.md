---
{}
---
<!-- coga:recurring-state -->

<!-- coga:blackboard -->

This blackboard persists across every run of this recurring task. A run reads
it at the start to pick up where the last run left off, and updates it at the
end with whatever the next run needs.

Dream's run ticket is deleted at completion. Dream keeps no durable state
here — every finding ends in a PR, a draft ticket, or a recorded marker
instead. `coga recurring` keeps Dream's serviced period in this blackboard's
`## Recurring` section. The run's history moves to
`coga/log/retired/recurring/dream.log` on deletion.

## Recurring

serviced_period: 2026-W51
