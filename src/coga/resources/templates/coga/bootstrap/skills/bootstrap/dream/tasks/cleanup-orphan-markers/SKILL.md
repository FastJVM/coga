---
name: bootstrap/dream/tasks/cleanup-orphan-markers
description: Find processed done tickets whose task directories survived Retro cleanup, then gate deletion through the public delete-task surface.
---

# Cleanup Orphan Markers

This Dream skill is the recovery path for done tickets whose blackboard already
contains the processed Retro marker from a knowledge PR but whose task
directory still exists. Normal Retro knowledge PRs delete the source task
directory in the same PR, so this skill should usually report no work.
No-durable-knowledge tickets are direct-deleted by the Phase 4 Retro pass and
never carry a marker, so they never reach this gate; for safety the gate still
excludes any `result: no-new-durable-knowledge` marker left behind by an older
run.

## Known Skill Contract

- Purpose: detect already-processed done tickets that are eligible for
  delete-only cleanup.
- Runs: this skill's `run.py` from the active Dream task, with the Python
  interpreter that runs `coga`:
  `python "$(python -c 'from coga.paths import script_skill_library as s; print(s("bootstrap/dream/tasks/cleanup-orphan-markers") / "run.py")')"`.
  The path resolves local-first, so a local override of this skill
  directory replaces the worker (`coga/edge-code`). A missing worker fails
  the phase. It takes no arguments and never advances the Dream task.
- Inputs: top-level task directories directly under `coga/tasks/`, the source task's
  `## Retro` marker in its `ticket.md` blackboard region, GitHub open PR
  metadata when available, and the public delete surface
  `bootstrap/delete-task` (`coga run delete-task`).
- May change: none directly. Cleanup deletion must go through the public
  `bootstrap/delete-task` surface inside a reviewable cleanup PR worktree.
- Action: `pr-required`
- Idempotency: a source task is skipped when its directory is already gone, the
  marker is absent, the marker has `result: no-new-durable-knowledge`, the task
  is not exactly `status: done`, or an open PR is already touching
  `coga/tasks/<slug>/`.
- Stop and ask: `coga run delete-task` is unavailable, open PR state cannot
  be checked when deletion would otherwise proceed, or the task slug is not an
  exact directory name.
- Output: append `## Dream Skill: cleanup-orphan-markers` to the Dream task
  blackboard with `no-op` or `human-needed` details.

## Detection Gate

A task is a cleanup candidate only when all of these are true:

- `coga/tasks/<slug>/ticket.md` has exact `status: done`;
- the `ticket.md` blackboard region of `coga/tasks/<slug>/` has a `## Retro` block containing both
  `skill: retro/done-ticket` and `status: processed`;
- that Retro block does not contain `result: no-new-durable-knowledge`;
- `<slug>` is the exact task directory name, not a prefix match, and that
  directory sits directly under `coga/tasks/`;
- no open PR is already touching `coga/tasks/<slug>/`;
- the public delete surface `bootstrap/delete-task` is available.

The scan reads only the direct children of `coga/tasks/`. A done ticket in a
grouped directory (a nested slug such as `recurring/<name>` or
`v1/<group>/<ticket>`) is never examined, so a `no-op` report says nothing
about orphaned markers under grouped slugs.

`bootstrap/delete-task` now ships, but until cleanup's PR-dispatch wiring
follows that contract, this skill reports eligible candidates as
`human-needed` and does not delete anything.
