---
title: Edge-era Dream
status: paused
step: 1 (body)
period_generation: fixture-generation
workflow:
  name: direct/body
  steps:
    - name: body
      assignee: agent
---

## Description

Unrelated instructions must survive.

The two deterministic phases (1 and 5) run Python workers directly from
this Dream task. Before each run, read the matching skill's
`## Known Skill Contract`, keep reads and writes inside its declared scope,
then invoke the exact command below with the Python interpreter that runs
`coga`. The worker inherits this task's `COGA_TASK_*` context, writes its
`## Dream Skill: <name>` section directly to this task's blackboard, and never
advances this task. An interpreter that cannot import the worker is a failed
phase, not permission to substitute another command. Do not create child worker tasks.

### Phase 1 — validate-drift

Read `bootstrap/dream/tasks/validate-drift`, then run
`python -m coga_edge.validate_drift`. The worker runs the same deterministic
surface as `coga validate --json`, classifies every issue, and appends
`## Dream Skill: validate-drift` to this task's blackboard.

### Phase 5 — cleanup-orphan-markers

Read `bootstrap/dream/tasks/cleanup-orphan-markers`, then run
`python -m coga_edge.cleanup_orphan_markers`. The worker detects cleanup
candidates and gates deletion through `bootstrap/delete-task`
(`coga run delete-task`). That delete surface ships, but until its cleanup
PR-dispatch wiring is finished the worker reports `human-needed` and deletes
nothing.

Keep the rest of this body unchanged.

<!-- coga:blackboard -->

Preserve this period's findings.
