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
