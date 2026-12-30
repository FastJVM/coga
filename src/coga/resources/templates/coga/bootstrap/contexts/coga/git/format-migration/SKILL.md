---
name: coga/git/format-migration
description: The temporary launch-time bridge that refuses stale workflows and applies and publishes legacy ticket and recurring state migrations.
---

# Format migration bridge

Temporary: simplify/13 added it, and simplify/9 removes it after
**2027-01-31**. It runs once at the start of an outermost ordinary task launch, a
named recurring launch and every recurring sweep (each repo of
`recurring --all`). Bootstrap targets, `--read-only`, prompt reports, nested
launches and the periods a sweep launches skip it.

- **Stale workflows refuse.** Any live ticket whose frozen workflow is
  `stale-workflow` ([recurring step scripts](../step-scripts/SKILL.md#recurring-step-scripts)) refuses the whole invocation. The refusal
  names the ref and `coga launch bootstrap/migrate-step-scripts`, and starts
  nothing. That migration can rewrite published branches, so the operator
  runs it.
- **Three local migrations apply automatically.** These are live tickets
  with a removed status (`in_progress`, or `draft` and `paused`;
  [coga/lifecycle](../../lifecycle/SKILL.md#status-whether-work-happens))
  and recurring templates whose serviced period is only in the legacy
  `coga/log.md` ledger ([coga/recurring](../../recurring/SKILL.md#upgrading-from-the-log-ledger)).
  A sweep runs the packaged `migrate-in-progress` and
  `migrate-removed-statuses` with `--apply` when the repo is active, and
  continues. A sweep never reaches `migrate-recurring-state`. If the tree
  being swept contains `coga/log.md`, it refuses first and names
  `coga launch bootstrap/migrate -- --apply`
  ([inactivity](../../recurring/scheduling/inactivity/SKILL.md)). Detection reads only
  discovered tickets; once it runs, `migrate-removed-statuses` also
  rewrites parked trees. An inactive repo skips the sweep, including `--force`, and
  names the manual commands. A launch prompts on stderr when stdin is a
  terminal. Declining, closing the prompt or running unattended stops the
  launch and prints the commands.
- **Checkout rules.** Before applying, the checkout must be on the base with
  a clean index and work tree: nothing untracked, and no ignored files under
  `tasks/` or `log/`. With a remote, the local base must equal the
  fetched `<remote>/<base>`. A target reached through a symlink refuses
  before any write. This check includes the contents and retired logs of
  [runs the ledger migration would delete](../../recurring/SKILL.md#upgrading-from-the-log-ledger).
  Outside Git the workers apply in place. A recurring
  sweep or named launch runs the bridge inside its
  [temporary worktree](../../recurring/SKILL.md#checkout-policy), which is
  already at the fetched base: there it skips these checks and the
  separate publication below, and the worktree's push publishes the
  migrated files with the run.
- **One publication.** `git/migration-publish` stages exactly the Coga-root
  files the workers changed. Each worker records the original and converted
  bytes in checkout-specific launch scratch. A concurrent launch or sweep
  stops and asks the operator to retry after the migration finishes. The publisher checks the original bytes against
  the base and stages the converted files in a temporary index. It commits `coga: migrate legacy ticket and recurring state` and
  pushes it as an ordinary fast-forward, before any other work. Without a
  remote the commit stays on the local base.
- **Recovery.** On worker failure, the bridge restores each changed file
  to its original bytes, including outside Git. If a file has since
  changed, it reports the path for reconciliation. A rejected push keeps the commit at
  `refs/coga/migration/pending` and also restores, so the next invocation
  detects the legacy state again and produces one fresh commit. Success
  deletes that ref. If the push succeeds and the local ref or index update
  fails, the diagnostic gives the published commit for recovery. If automatic
  recovery fails, reconcile the named files and remove the retained migration
  scratch directory before retrying. Every
  bridge refusal, skip or failure also skips the session
  exit ([session publish](../session-publish/SKILL.md)), so nothing unrelated publishes. A checkout
  refusal that comes before the bridge keeps its existing behavior.

A current-format repo pays one task walk and no Git call.
