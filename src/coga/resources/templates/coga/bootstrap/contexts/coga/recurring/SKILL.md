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
  [`git/recurring-exit`](../git/step-scripts/SKILL.md#recurring-step-scripts); the
  worktree's push publishes the removal. A `done` leftover (one finished by
  hand without that script) is deleted by the next sweep unless it carries
  a `## Step exit failure` record; `coga sync <ref>` retries that handoff.
- Canceling a run (`coga mark canceled recurring/<name> --message <reason>`)
  frees its job: once the cancellation is on the base, the next sweep or named
  launch deletes the run like a `done` leftover, under the same exception. Its
  events, the reason included, move to the retired log. `serviced_period:`
  does not change, so the job runs again in its next period; to rerun the
  current one, use `coga recurring launch <name>`. To pause a job, disable or
  park it ([selection and state](templates/SKILL.md#selection-and-state)).
- A run the launch leaves open (timeout, failed `ticket.py`, refused or
  unfinished agent session) is blocked by the runner as actor
  `system:recurring`, through the same write as `coga block`. That ticket is
  the failure record: answer it with `coga unblock`, then `coga launch` it to
  completion, or cancel or delete it. That work happens in your own checkout, outside
  any recurring worktree; commit and push the result, including the run's
  removal, yourself. When a step hands off to a human, the open ask
  names the person whose action the workflow needs.
- While any other run ticket exists, the template has an **open run**:
  the sweep skips it and reports its status and any open ask or pending
  exit handoff in the [alert and outcome line](scheduling/SKILL.md#what-a-sweep-does-per-template).
  `--force` does not override this.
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

Each repository run ends with one publication: everything its jobs changed
in the [worktree](#checkout-policy), committed as `coga: recurring run`,
rebased once onto a fresh fetch of `<remote>/<base>` (the base moves while
jobs run: the owner's own publishes, merged pull requests, a job's direct
push) and pushed there. That covers the run tickets (or their removal
and retired logs), the template blackboards, every other file a job wrote
(for example the blocker-reminders `last_reminded` watermark on another
ticket's blackboard) and the session log. Logs under `coga/log/` and ticket
`events.log` files are added even when a user ignore rule such as `*.log`
hides them.

- The sweep's outcome lines (`run <period> ok|failed|skipped`, tagged
  `recurring/<name>`) go to the session log `coga/log/<session-id>.log`.
  While the run ticket exists, `coga show recurring/<name>` includes
  matching session outcomes. After deletion, read the session logs directly.
- A rebase conflict or a rejected push is not retried. The run exits 2 and
  alerts with the unpushed commits, which stay in the repository's object
  store until Git garbage-collects them; reconcile them by hand, for example
  with `git cherry-pick <start>..<head>`. Work the owner has not pushed yet
  never meets the run here: a conflict with it surfaces in the owner's own
  merge or pull request.
- An interrupted run (Ctrl-C) lets the child stop, then commits what its
  jobs changed without rebasing or pushing it, and alerts with that commit
  for the same by-hand reconciliation before the worktree is removed.
- Recovery tickets from older Coga (`recurring/publish-state` workflow,
  `git/recurring-publish` script) no longer sync. Re-run the sweep, or delete
  the recovery ticket.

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
and never lowers a value already there. It deletes `done` and `canceled` run tickets unless
they carry a pending exit handoff, and lists every other run as an open run.
It reports malformed ledger lines and refs whose template is absent or
parked; a template with only malformed lines needs `serviced_period:` set by
hand. A second `--apply` changes nothing. It edits only the working tree:
commit and publish the result. Until a template is migrated, the sweep, a
named launch and `coga validate` refuse it rather than re-fire a
serviced period.

A sweep never runs this migration. If the tree being swept contains
`coga/log.md`, even a forced sweep refuses and names `coga launch bootstrap/migrate -- --apply`
([inactivity](scheduling/inactivity/SKILL.md)). Until 2027-01-31 the
temporary format bridge ([coga/git/format-migration](../git/format-migration/SKILL.md))
still covers a named launch: it asks first when attended, and otherwise
refuses with the command. The bridge uses the same selection rules: it keeps
a higher existing value, deletes eligible `done` and `canceled` runs and retires their logs,
and leaves open runs and pending exit handoffs.

## Checkout policy

Recurring work never runs in the owner's checkout, so the owner can keep
working while it runs. `coga recurring`, `coga recurring launch <name>`
(and aliases such as `coga dream`) and each repository of `--all` run that
repository's work in its own temporary linked worktree:

1. In the invoking checkout Coga reads only the configuration and applies
   the owner gate. Recurring work is never part of the invoking ticket: the
   process drops its `COGA_TASK_*` environment (so a failure reports no
   `## Recipe Failure` onto that ticket) and skips its session exit, even
   when it refuses early. It then picks the publication remote (the base branch's
   upstream, else `origin`) and the base (`<remote>/HEAD`, or the remote's
   default branch; select another with `git remote set-head <remote> <base>`).
2. In the checkout's locked [launch scratch](../launch/SKILL.md#run-state),
   it runs `git worktree prune`, fetches `<remote>/<base>`, and adds a
   worktree with a detached `HEAD` at that commit, named after the host
   repository. Fetch and the final push run in the invoking checkout, so a
   relative remote URL resolves as configured. The fetches update the
   remote-tracking ref and leave the owner's `FETCH_HEAD` intact.
   A base without the Coga root runs nothing and alerts.
3. A child `coga` process runs every due job of the repository there, in
   sequence, including Dream and Retro when a recurring run invokes them.
   It reads the owner's `coga.local.toml` (for example `[upstream]
   checkouts`) through `COGA_LOCAL_CONFIG`. Only commands in this worktree
   reuse it and its local settings. A job starting a sweep of another
   repository gets that repository's own worktree and settings.
4. Everything the jobs changed is [published](#publication) and the
   worktree is removed, on success and on failure. A crashed run's scratch
   is removed by the next launch's orphan sweep, and that run's
   `git worktree prune` then clears its registration.

The owner's checkout (branch, uncommitted edits, current ticket) is never
read for state, never blocks a run and is never modified; its session exit
is skipped too. A job that needs another branch creates it inside the
worktree and ends back on the detached `HEAD`: a run that leaves `HEAD` on a
branch, or off the fetched base's history, publishes nothing and alerts.
Outside Git the work runs in place, with nothing to publish. A Git
repository without a remote refuses.

`coga recurring --all <path>` runs each repository at most once per
invocation, even when it finds several checkouts of it, starting from the
first checkout in path order. A repository is identified by the normalized
URL of its base remote: `https://`, `ssh://` and `user@host:owner/repo`
spellings agree, and a relative local remote resolves against the checkout.
With no remote it is the Git common directory, which linked worktrees share;
outside Git it is the checkout's path. The summary counts repositories, not
checkouts.

## Commands

`coga recurring` sweeps due templates; `coga recurring launch <name>` (and
default aliases such as `coga dream`) runs one now for the current period,
regardless of `serviced_period:`, subject to the
[named launch checks](scheduling/SKILL.md#variants).
`coga recurring list` inspects templates. If an enabled job has no local or packaged definition,
the scan and `coga validate` identify its entry in `recurring/jobs.toml`.
Remove that entry to stop selecting it. Validation also identifies unused
disabled entries and repo aliases that still launch a missing job. It checks
alias targets against local and bundled definitions even when `jobs.toml`
contains an invalid value.

Bundled definitions come from the running Coga install. For an editable
install, keep its source checkout clean and on its base branch throughout
the sweep, even when sweeping another repository. Each sweep checks the
package directory before scanning. A different branch, detached HEAD,
merge, rebase, dirty tree or unverifiable base produces a warning on stderr
and in the sweep's session log. An inactive repository with only inactivity
skips gets the stderr warning alone. The sweep continues. It uses one package
path but reads live files, so switching branches mid-sweep can still change
or hide jobs. A missing-definition error includes the searched path and,
for a source checkout, its current branch.

Templates are written by hand ([authoring](templates/SKILL.md#authoring)).
What each spelling does is in
[scheduling](scheduling/SKILL.md#variants); flags are `coga recurring --help`'s.

## Where each part is specified

- [coga/recurring/templates](templates/SKILL.md) — template fields, parking,
  the template-to-run transform, hand authoring, cross-run state surfaces, the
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
