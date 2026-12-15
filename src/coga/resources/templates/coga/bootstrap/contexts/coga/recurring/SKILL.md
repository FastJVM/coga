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

Each firing appends one outcome line to the session log for reporting.
The ref is `recurring/<name>` and the actor is `system:recurring`. The outcomes are
`run <period> ok`, `run <period> failed (<reason>)` or
`run <period> skipped (<reason>)`. A template that is merely not due gets no
line. `coga recurring` and `coga recurring launch` exit 2 when any template
was skipped, refused or failed.

## Publication

Publication is split by owner, and neither publisher ever publishes code or
other tickets:

- `git/recurring-exit` publishes only the run: its task files with its
  `events.log`, or, when it is `done`, their removal plus the run's retired
  logs ([logs](../git/SKILL.md#logs)).
- The runner publishes the template blackboards and the removal of any
  finished leftovers with their retired logs in one commit. Each state file
  combines the remote definition above the fence with the local blackboard
  below it. A later sweep can also publish cursors advanced during manual
  completion.
- The sweep's outcome lines (`run <period> ok|failed|skipped`, tagged
  `recurring/<name>`) go to the session log `coga/log/<session-id>.log`,
  which the [session publish](../git/SKILL.md#session-publish) publishes when
  the `coga recurring` process ends. While the run ticket exists,
  `coga show recurring/<name>` includes matching session outcomes. After
  deletion, read the session logs directly.

If the runner's push fails, its diagnostic names a local recovery ticket.
Fix the cause and run `coga sync <recovery-ticket>` in the original checkout.
Its exit script retries the selected paths, then removes the
recovery ticket. This works even when the run itself has already been deleted.

Before upgrading from the shared log, finish pending publication retries.
If an older recovery ticket fails with `unrecognized arguments: --log-ref`
after upgrading, edit the JSON in its `## Context`. Remove each
`"--log-ref"` and the immediately following `"recurring/<name>"` from
`args`, keeping the JSON valid. Preserve all `--state` and `--remove` pairs,
the base and the remote. Run `coga sync <recovery-ticket>` again.

## Upgrading from the log ledger

Older Coga decided "already serviced" from `created|reused recurring/<name>
for <period>` lines in `coga/log.md`. `coga launch bootstrap/migrate --
--apply` seeds enabled templates from records whose message names the same
job as the log entry. It preserves a malformed existing `## Recurring`
section for manual repair, reports skipped records, then
deletes `coga/log.md` ([coga/git](../git/SKILL.md#logs)); the sweep, a named
launch and validation name that command while a template is
unmigrated. The older standalone command below still works, run once from
the repo before the first sweep:

```bash
coga launch bootstrap/migrate-recurring-state                        # report only
coga launch bootstrap/migrate-recurring-state -- --apply             # write the changes
coga launch bootstrap/migrate-recurring-state -- --all <path> [--apply]
```

Like every launch it needs a configured user, and `--read-only` refuses
`--apply`. A relative `--all` path resolves against the directory `coga` was
run from. The command ticket is temporary and will be removed.

It writes the greatest valid ledger period into each enabled template's
`## Recurring` section (creating a package-backed job's carrier when needed)
and never lowers a value already there. It deletes `done` run tickets unless
they carry a pending exit handoff, and lists every other run as an open run.
It reports malformed ledger lines and refs whose template is absent or
parked; a template with only malformed lines needs `serviced_period:` set by
hand. A second `--apply` changes nothing. It edits only the working tree:
commit and publish the result. Until a template is migrated, the sweep, a
named launch and `coga validate` refuse it rather than re-fire a
serviced period.

Until 2027-03-09 the temporary format bridge ([coga/git](../git/SKILL.md#format-migration-bridge))
runs this migration with `--apply` at the start of a sweep in an active repo.
The sweep then schedules from the migrated periods in the same invocation.
The bridge uses the same selection rules: it keeps a higher existing value,
deletes eligible `done` runs and retires their logs, and leaves open runs and
pending exit handoffs. An inactive repo skips the sweep, including a
forced sweep, and names the manual commands. A named launch asks first when attended, and
otherwise refuses with the command.

## Checkout policy

Run recurring work in an ordinary checkout of the base branch on the
recurring owner's host; no separate clone or worktree per sweep is needed.
`coga recurring` and `coga recurring launch <name>` pull the base in place
before they create anything: they fast-forward the checkout to
`<remote>/<base>` and refuse, creating nothing, when it is off the base,
ahead of or diverged from the remote, or holds uncommitted ticket edits.
[Recurring step scripts](../git/SKILL.md#recurring-step-scripts) owns that
check and how Coga identifies the base. Run every job and child step in that
checkout, including Dream and Retro when the recurring run invokes them.
Switch branches there when a job needs another branch.

Each run's step changes and the runner's state commit publish to the base
remote ([publication](#publication)), so the
checkout must be a clone or linked worktree of the hosting remote, not of
another local repository. If an exit leaves an unpublished transition,
preserve the checkout for
[handoff recovery](../workflows/SKILL.md#step-scripts).

`coga recurring --all <path>` sweeps each repository at most once per
invocation, even when it finds several checkouts of it. A repository is
identified by the normalized URL of its base remote: `https://`, `ssh://`
and `user@host:owner/repo` spellings agree, and a relative local remote
resolves against the checkout. With no remote it is the Git common
directory, which linked worktrees share; outside Git it is the checkout's
path. Checkouts of one repository are tried in path order. A checkout whose
preparation refuses is skipped with its reason printed, and the next one is
tried; any other refusal, including the sweep's own, ends that repository.
A repository with no usable checkout counts as failed and sends one alert.
The summary counts repositories, not checkouts.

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
  serviced period, sweep order, the command variants
  and gates, TTY admission; its leaf [inactivity](scheduling/inactivity/SKILL.md)
  owns the repo-inactivity gate.
- [coga/recurring/delegation](delegation/SKILL.md) — `delegate:` periods
  serviced by one bootstrap agent launch; never a nested `coga launch`.
- [coga/recurring/autofix](autofix/SKILL.md) — the bundled daily job that
  files draft tickets from problem lines in the logs, and template-damage
  detection.
- [coga/period-task](../period-task/SKILL.md) — the small context the creator
  attaches to every run ticket: parent-blackboard state versus per-run scratch.
- [Dream template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/dream/ticket.md) — the built-in janitor template and its fixed
  phases; REM for repo-specific maintenance.
- Internals:
  [recurring-admission](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/recurring-admission/SKILL.md)
  (scan selection, routing and `--all`).

Attaching `coga/recurring` composes only this overview; attach the child you need.
