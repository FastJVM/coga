---
name: coga/recurring/scheduling
description: How a recurring sweep runs due work — period keys and the serviced period, per-template decisions, launch order, the sweep variants and gates, TTY admission, failures and the exit code; repo inactivity lives in its leaf.
---

# Recurring scheduling and sweeps

The repo-inactivity gate and `run_when_inactive` are in the leaf
[coga/recurring/scheduling/inactivity](inactivity/SKILL.md).

## Periods and the serviced period

The scan takes each template's last firing strictly before now and buckets it
into a period key: hourly → `YYYY-MM-DD-HH`, daily → `YYYY-MM-DD`, weekly
(day-of-week set) → `YYYY-Www`, monthly (day-of-month set) → `YYYY-MM`,
anything else → `YYYYMMDDTHHMM`. When the schedule fires more than once in
its month, week or day bucket (`0 9 * * 1-5`, `0 9 1,15 * *`, `0 9,17 * * *`),
the key steps down to the day, then the hour, so each firing gets its own
period; it never goes finer than an hour, so sub-hourly schedules keep one
period per hour.

The high-water mark is `serviced_period:` under `## Recurring` in the
template's blackboard (the local definition, or a package-backed job's
carrier). Periods compare by calendar position, not spelling. A period at or
below it is not re-created. A missing section means "never serviced". A
malformed value, or a template without exactly one blackboard fence, is a
template error in the sweep, `coga recurring list`, `coga status` and
`coga validate`, never "ran this period". `coga/log.md` is never read for it;
a template whose old ledger lines are not yet migrated is refused
([upgrading](../SKILL.md#upgrading-from-the-log-ledger)).

Current period only: missed periods are not chased, so a monthly run of a
weekly template produces one run. A new template's first sweep services the
most recent past firing ([templates](../templates/SKILL.md#first-firing-is-retroactive)).

## What a sweep does per template

A sweep walks the effective catalog, not the local directory: every
**enabled** job, local or bundled, per
[selection and state](../templates/SKILL.md#selection-and-state). Disabled,
parked and unselected jobs are not scheduled, and a selection or state error
is one template error that leaves healthy jobs running.

For each enabled template, in order:

1. A `done` or `canceled` run ticket without a `## Step exit failure` record is a leftover:
   it is deleted (and its removal published with the sweep's state commit).
2. The sweep skips every other open run, alerts its owner and logs
   `skipped (open run (<status>))`. For a blocked run, the alert and log
   include the oldest unresolved `## Blockers` ask as `Open ask: <ask>`.
   Any pending exit handoff appears after the ask or on its own.
   With either detail the log reads `skipped (open run (<status>): <detail>)`,
   subject to the usual 300-character limit on the skip reason. An unreadable
   run or blocker record reports `unknown` with the read error. The sweep
   leaves the run in place and continues with the next template.
3. A period already serviced is not due (no outcome line).
4. Otherwise the run ticket is created, `serviced_period:` written, and the
   run launched ([run lifecycle](../SKILL.md#run-lifecycle)).

Launches are sequential, most-overdue first, except that `dream` and then
[`autofix`](../autofix/SKILL.md) launch after every other due job
(`recurring.LAUNCH_LAST`). The sweep prints a scan table before launching.
Its time column reads `ready` (under 24 hours) or `overdue Nd` only for a job
found due, including one skipped because no agent can run. A serviced period,
an open run and an inactivity skip read `last due <date>`, which says nothing
about lateness.

## Variants

`coga recurring` scans the current repository in its temporary worktree. `--all <path>` discovers workspaces
and sweeps each repository once
([checkout policy](../SKILL.md#checkout-policy)). `--force` ignores the schedule and
`serviced_period:`, never an open run. `coga recurring launch <name>` runs a
named template for the current period even if already serviced. It refuses
an open run or a disabled, parked or unselected job. When a recurring owner
is configured, only that operator can launch a named job or run a sweep.
`--interactive` uses attended conduct for agent work.

### Overlapping sweeps are not prevented

The owner gate names one operator, not one checkout, and there is no claim or
lock. A sweep that starts after another one has pushed reads that sweep's
`serviced_period:` from the fetched base and skips the period. Until that
final push, a second sweep by the same owner from another clone or machine
sees nothing serviced and runs the same jobs again.

The duplicate can do harm, not only waste work. On 2026-11-23 two clones of
one repository serviced the same week. Dream ran twice, and a repeated job
force-pushed a pull request branch that the other clone had checked out with
uncommitted changes. Coga does not refuse the second sweep (known limitation,
no follow-up ticket). Sweep a repository from one checkout, and wait for a
sweep to finish publishing before starting another.

## Admission

The scan reads local templates, tickets and each template's `## Recurring`
section. Without a terminal, deterministic steps run and agent phases are
refused: a template that needs an agent before any `ticket.py` is skipped
with a `skipped (<reason>)` line, and a run whose `ticket.py` leaves an agent
step open is blocked with that reason.

## Failures and exit code

A repository whose [temporary worktree](../SKILL.md#checkout-policy) cannot
be created (no Git remote, an unknown base, a failed fetch) runs nothing: the
sweep or named launch exits 2 and sends one alert. A rejected final push, or
a job that left the worktree on a branch, also exits 2 with one alert.

One template's failure never cancels the rest: the sweep records it and runs
every later due template. A template that cannot be scanned or created
(`## Template errors`: unloadable, malformed or unmigrated state, failed
create) logs `failed (<reason>)` and is named on stderr, in the alert and in
`problems:`. A run left blocked logs `failed (the runner blocked it:
<reason>)`. The sweep and a named launch exit 2 when any template was
skipped, refused or failed, or when the worktree's push did not publish;
otherwise 0. These outcome lines are what the
[autofix](../autofix/SKILL.md) job reads.
