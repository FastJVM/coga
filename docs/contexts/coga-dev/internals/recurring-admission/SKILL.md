---
name: coga-dev/internals/recurring-admission
description: How a recurring sweep selects due periods from local state (`recurring.scan_due`), routes them through `recurring_runner.run_recurring_scan`, applies the recurring owner, hands the work to a temporary worktree, and fans `--all` out once per repository; periods no longer carry generation tokens.
---

# Recurring admission

`recurring.scan_due` selects work from local templates, run tickets and each
template's `## Recurring` / `serviced_period:` (`recurring.serviced_period`,
`recurring_state.read_serviced_period`; `LegacyLedger` only detects
unmigrated `coga/log.md` ledger lines). Per template it deletes a `done`
leftover (`existing_run`), reports any other run as `open_run`, and creates
new runs through `create_template`, which writes `serviced_period:` last and
discards a partial run on failure (`_discard_partial_run`).
`recurring_runner.run_recurring_scan` launches the created runs in sequence
through `_launch_period` (snapshot and restore of `## Recurring`,
`_block_if_unfinished`, one outcome line via `_log_outcome`). Template and
launch dispatch both recognize step scripts. Stateless delegates start
through the same local launch service.

The configured recurring owner applies across entry points. Every entry
point (`run_recurring_scan`, `run_recurring_named`, `run_recurring_all_repos`)
first calls `recurring_checkout.detach_from_invoker`, which drops the
`COGA_TASK_*` environment and suppresses the session exit before any refusal
can return. In the invoking checkout the scan and named launch apply only the
owner gate, then `_worktree_run` calls `recurring_checkout.run_in_worktree`, which
creates the worktree, re-runs the same command there as a child with
`COGA_RECURRING_WORKTREE=1` and `COGA_LOCAL_CONFIG`, then commits, pushes
and removes the worktree (contract in `coga/recurring` "Checkout policy").
Inside the worktree `_worktree_run` returns None, so the same functions do
the work; outside Git `run_in_worktree` returns None and the work runs in
place. The worktree sits in the invoking checkout's `launch_tmp_scope`, so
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
