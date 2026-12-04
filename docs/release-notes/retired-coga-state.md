# Retired `.coga/` state release notes

Coga is retiring the hidden `coga/.coga/` directory. Durable state belongs in
tracked files; disposable launch scratch belongs in the launch work directory
outside the checkout ([coga/launch](../../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md#run-state)).

What changed:

- `coga megalaunch --relaunch` is removed, and `--pick` no longer saves its
  selection to `.coga/megalaunch-selection.json`. For a repeatable batch, put
  its tasks in one `tasks/` sub-directory, numbered for order, and run
  `coga megalaunch <dir>`.
- Dream's decide-half scans write their shard files to the launch scratch
  (`$TMPDIR/dream-scans/<phase>/`) instead of `.coga/dream-scans/`. A
  `partial` scan records its unread paths on the Dream blackboard; the scratch
  directory ends with the launch.
- `coga validate` no longer reports `legacy-state` warnings for
  `.coga/data/` and `.coga/tmp/`, and launches no longer read pre-upgrade
  `step-exit-failed` markers under `.coga/data/tasks/`. Finish any such
  pending handoff before upgrading.

Coga does not delete an existing `.coga/` directory, and `.coga/` stays in the
managed `.gitignore` so its contents cannot be committed by accident. It may
hold unique work, such as `rebase-saved/` backups or old run records. Review it,
keep what you need, then delete it by hand.

Recurring run records (`.coga/recurring-runs/`) and the clone-scope ledger
(`.coga/recurring-clone/`) are retired separately by the recurring redesign.
