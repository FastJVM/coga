# Retired `.coga/` state release notes

Coga is retiring the hidden `coga/.coga/` directory. Durable state belongs in
tracked files; disposable launch scratch belongs in the launch work directory
outside the checkout ([coga/launch](../../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md#run-state)).

What changed:

- `coga megalaunch --relaunch` is removed, and `--pick` no longer saves its
  selection to `.coga/megalaunch-selection.json`. For a repeatable batch, put
  its tasks in one `tasks/` sub-directory, numbered for order, and run
  `coga megalaunch <dir>`. This sweeps eligible tickets in that directory. Use
  `coga megalaunch --pick <dir>` to include drafts or paused tasks.
- Dream's decide-half scans write their shard files to the launch scratch
  (`$TMPDIR/dream-scans/<phase>/`) instead of `.coga/dream-scans/`. A
  `partial` scan records its unread paths on the Dream blackboard; the scratch
  directory ends with the launch.
- `coga validate` no longer reports `legacy-state` warnings for
  `.coga/data/` and `.coga/tmp/`, and launches no longer read pre-upgrade
  `step-exit-failed` markers under `.coga/data/tasks/`. Finish any such
  pending handoff before upgrading.

Upgrading leaves existing `.coga/` files in place. The managed `.gitignore`
still covers this directory. Inspect retired files before removing them by
hand, especially `rebase-saved/` backups that may contain unique work.

Keep `.coga/recurring-runs/` and `.coga/recurring-clone/` in place while
your installed version uses them. They hold run records and the clone's
serviced-period ledger. The recurring redesign handles their retirement.
