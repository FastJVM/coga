---
name: coga/recurring
description: Overview of Coga's recurring system — templates, run tickets, the sweep commands, the run lifecycle and publication, the ledger migration, and which child topic owns each part; attaching it does not load the children.
---

# Recurring tasks

A recurring **template** is a ticket-format directory at `coga/recurring/<name>/` whose
`ticket.md` carries a `schedule:` cron. When a template is due, `coga recurring`
copies it into one disposable **run ticket** at the stable ref `recurring/<name>`
(`coga/tasks/recurring/<name>/`), records the period in the template's blackboard
(`## Recurring` / `serviced_period:`), and launches the run through the ordinary
task lifecycle ([periods](scheduling/SKILL.md#periods-and-the-serviced-period)).

The model is a daily, attended `coga recurring` the owner starts in a
terminal. Unattended cron is a later goal, not designed for yet.

That is the default `scope: repo`. A `scope: clone` template instead runs its
`ticket.py` once per period in every clone, with no period task, for work on
clone- or machine-local state such as local branches
([scheduling](scheduling/SKILL.md#repo-scope-and-clone-scope)).

Templates live outside `tasks/` on purpose: anything with a `ticket.md` under
`coga/tasks/` is a task, and a template has no `status:`, is never launched
directly, and survives across periods. A directory whose name starts with `_`
is parked and ignored.

## Run lifecycle

- A due template with no run ticket gets one, created `active`. The period is
  written to `serviced_period:` after the run is fully created and before
  launch; a failed creation deletes the partial run and records nothing.
- A run that finishes is deleted at completion by its `exit` step script,
  [`git/recurring-exit`](../git/SKILL.md#recurring-step-scripts), which
  publishes the removal first. A `done` leftover (no Git, or deleted by hand
  later) is deleted by the next sweep unless it carries a
  `## Step exit failure` record; `coga sync <ref>` retries that handoff.
- A run the launch leaves open (timeout, failed `ticket.py`, refused or
  unfinished agent session) is blocked by the runner as actor
  `system:recurring`, through the same write as `coga block`. That ticket is
  the failure record: answer it with `coga unblock`, then `coga launch` it to
  completion, or delete it. When a step hands off to a human, the open ask
  names the person whose action the workflow needs.
- While a run ticket exists in any status, the template is an **open run**:
  the sweep skips it with a notification and a `skipped (open run
  (<status>))` outcome line. `--force` does not override this.
- `serviced_period:` is sweep-owned. A run may rewrite the rest of its
  template's blackboard (its `state_keys` cursors), but if it changes that
  field the runner restores it and notes `recurring state rewritten by run;
  restored` in the outcome line.

Each firing appends one outcome line to `coga/log.md` (history only, never
read back), ref `recurring/<name>`, actor `system:recurring`:
`run <period> ok`, `run <period> failed (<reason>)` or
`run <period> skipped (<reason>)`. A template that is merely not due gets no
line. `coga recurring` and `coga recurring launch` exit 2 when any template
was skipped, refused or failed.

## Publication

Publication is split by owner, and neither publisher ever publishes code or
other tickets:

- `git/recurring-exit` publishes only the run: its task files, or their
  removal when it is `done`, plus the run's own `coga/log.md` lines.
- The runner publishes the template blackboards, the removal of any finished
  leftovers, and the outcome lines in one commit. Each state file combines
  the remote definition above the fence with the local blackboard below it.
  A later sweep can also publish cursors advanced during manual completion.

If the runner's push fails, its diagnostic names a local recovery ticket.
Fix the cause and run `coga sync <recovery-ticket>` in the original checkout.
Its exit script retries the selected paths and audit refs, then removes the
recovery ticket. This works even when the run itself has already been deleted.

## Upgrading from the log ledger

Older Coga decided "already serviced" from `created|reused recurring/<name>
for <period>` lines in `coga/log.md`. After upgrading, run once from the repo,
before the first sweep or trim-log:

```bash
python -m coga_edge.migrate_recurring_state            # report only
python -m coga_edge.migrate_recurring_state --apply    # write the changes
python -m coga_edge.migrate_recurring_state --all <path> [--apply]
```

It writes the greatest valid ledger period into each enabled template's
`## Recurring` section (creating a package-backed job's carrier when needed)
and never lowers a value already there. It deletes `done` run tickets unless
they carry a pending exit handoff, and lists every other run as an open run.
It reports malformed ledger lines and refs whose template is absent or
parked; a template with only malformed lines needs `serviced_period:` set by
hand. A second `--apply` changes nothing. It edits only the working tree:
commit and publish the result. Until a template is migrated, the sweep, a
named launch, `coga validate` and trim-log refuse it rather than re-fire a
serviced period or trim the evidence.

## Checkout policy

Run recurring work from a disposable clone or linked Git worktree in a visible,
run-specific directory under `/tmp`. Verify that it has the intended branch
and revision before launching jobs. Before creating a period, the sweep checks
that the checkout is on the expected base. Each period publishes onto the
remote tip, so the local base must equal `<remote>/<base>` or be behind it.
[Recurring step scripts](../git/SKILL.md#recurring-step-scripts) describes how
Coga identifies the base. Run every job and child step in that checkout,
including Dream and Retro when the recurring run invokes them.
Switch branches there when a job needs another branch.

Each run's step changes and the runner's state commit publish to the base
remote ([publication](#publication)), so use a
linked worktree or a clone of the hosting remote, not of the local
repository. Keep run reports and state needed by later runs in visible paths
in the original repository. If an exit leaves an unpublished transition,
preserve the checkout and report its path for
[handoff recovery](../workflows/SKILL.md#step-scripts). Otherwise remove the
checkout and its temporary directory at the end of the run. Report the path
if cleanup fails so an operator can inspect it.

## Commands

`coga recurring` sweeps due templates; `coga recurring launch <name>` (and
default aliases such as `coga dream`) runs one now for the current period,
whatever `serviced_period:` says, refused only by an open run;
`coga recurring list` inspects templates. If an enabled job has no local or packaged definition,
the scan and `coga validate` identify its entry in `recurring/jobs.toml`.
Remove that entry to stop selecting it. Validation also identifies unused
disabled entries and repo aliases that still launch a missing job. It checks
alias targets against local and bundled definitions even when `jobs.toml`
contains an invalid value.

`coga promote-recurring` creates a template from a task. What each spelling does is in
[scheduling](scheduling/SKILL.md#variants); flags are `coga recurring --help`'s.

## Where each part is specified

- [coga/recurring/templates](templates/SKILL.md) — template fields, parking,
  the template-to-run transform, promotion, cross-run state surfaces, the
  `ticket.py` authoring and reporting contract.
- [coga/recurring/scheduling](scheduling/SKILL.md) — period keys and the
  serviced period, repo and clone scope, sweep order, the command variants
  and gates, TTY admission; its leaf [inactivity](scheduling/inactivity/SKILL.md)
  owns the repo-inactivity gate.
- [coga/recurring/delegation](delegation/SKILL.md) — `delegate:` periods
  serviced by one bootstrap agent launch; never a nested `coga launch`.
- [coga/recurring/autofix](autofix/SKILL.md) — the post-sweep run record,
  one-shot analyst, autofix tickets, and template-damage detection.
- [coga/period-task](../period-task/SKILL.md) — the small context the creator
  attaches to every run ticket: parent-blackboard state versus per-run scratch.
- [Dream template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/dream/ticket.md) — the built-in janitor template and its fixed
  phases; REM for repo-specific maintenance.
- Internals:
  [recurring-admission](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/recurring-admission/SKILL.md)
  (scan selection, routing and `--all`),
  [recurring-clone](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/recurring-clone/SKILL.md)
  (clone-scoped runs) and
  [recurring-autofix](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/recurring-autofix/SKILL.md)
  (analyst spawning and parsing).

Attaching `coga/recurring` composes only this overview; attach the child you need.

Procedures live in skills, e.g. `coga/recurring/verify` (fire a template in a
disposable clone before it merges).
