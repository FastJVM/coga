---
name: coga-dev/internals/recurring-admission
description: How a recurring sweep selects due periods from local state (`recurring.scan_due`), routes them through `recurring_runner.run_recurring_scan`, applies the recurring owner, hands the work to a temporary worktree, and fans `--all` out once per repository; periods no longer carry generation tokens.
---

# Recurring admission

`recurring.scan_due` selects work from local templates, run tickets and each
template's `## Recurring` / `serviced_period:` (`recurring.serviced_period`,
`recurring_state.read_serviced_period`; `LegacyLedger` only detects
unmigrated `coga/log.md` ledger lines). Per template it deletes a `done`
or `canceled` leftover (`existing_run`), reports any other run as `open_run`, and creates
new runs through `create_template`, which writes `serviced_period:` last and
discards a partial run on failure (`_discard_partial_run`).
`recurring_runner.run_recurring_scan` launches the created runs in sequence
through `_launch_period` (snapshot and restore of `## Recurring`,
`_block_if_unfinished`, one outcome line via `_log_outcome`). Template and
launch dispatch both recognize step scripts. Stateless delegates start
through the same local launch service.

After alias expansion, `cli._session_exit_wanted` excludes `recurring`
and `run recurring-scan` before argument parsing or strict user checks.
The scan recipe, named launch and `--all` each call
`recurring_checkout.detach_from_invoker` to drop the invoking ticket's
environment. The recipe does this before argparse can exit and cause
`run_reported` to append a failure to that ticket.

The configured recurring owner applies across entry points. After the
owner and agent checks, `_worktree_run` calls
`recurring_checkout.run_in_worktree`, which creates the worktree and starts
a child with `COGA_RECURRING_WORKTREE` set to its absolute Coga root and
`COGA_LOCAL_CONFIG` set to the operator's file. Only that root uses the
override, runs the scan in place and skips separate migration publication.
The child also receives `COGA_RECURRING_REMOTE` and `COGA_RECURRING_BASE`.
`recurring_checkout.recurring_target` scopes them to that same root for
`close-merged` and `git/ticket-exit`.
The parent commits, pushes and removes the worktree (contract in
`coga/recurring` "Checkout policy"). Outside Git, `run_in_worktree` returns
None and the work runs in place.

After that handoff, `run_recurring_scan` checks `paths.log_path` in the tree
being swept. Its presence refuses the sweep before activity detection or
format migration (`validate.LEGACY_SHARED_LOG_MESSAGE`). The activity reader
propagates file read and decoding errors to `check_activity`, which warns
even when the format bridge requested the check during a forced sweep.

The worktree sits in the invoking checkout's `launch_tmp_scope`, so
`sweep_orphans` removes a crashed run's tree before the next `worktree prune`. `git/recurring-exit` only deletes a finished run, so core
imports no packaged workflow script code for publication.

`--all` groups discovered checkouts by `recurring_checkout.repo_identity`
(behavior in `coga/recurring` "Checkout policy"). For each repository the
parent loads the first checkout's config and applies the owner gate, then
starts `coga run recurring-scan` there as a child, which makes its own
worktree. A child failure is that repository's failure. The identity set
lives only in `run_recurring_all_repos`.

Periods carry no admission token: the earlier `period_generation` and
`launch_generation` frontmatter is gone, and `validate` reports either key as
`obsolete-key`.
