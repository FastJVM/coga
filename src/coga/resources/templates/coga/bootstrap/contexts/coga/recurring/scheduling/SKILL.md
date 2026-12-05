---
name: coga/recurring/scheduling
description: How a recurring sweep runs due work — period keys and the serviced period, repo and clone scope, per-template decisions, launch order, the sweep variants and gates, TTY admission, failures and the exit code; repo inactivity lives in its leaf.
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

## Repo scope and clone scope

Repo-scoped jobs create a run ticket and record `serviced_period:` in the
template. Clone-scoped jobs use a machine-local ledger and launch their
template script directly. A configured recurring owner selects who runs the
repo's jobs.

## What a sweep does per template

A sweep walks the effective catalog, not the local directory: every
**enabled** job, local or bundled, per
[selection and state](../templates/SKILL.md#selection-and-state). Disabled,
parked and unselected jobs are not scheduled, and a selection or state error
is one template error that leaves healthy jobs running.

For each enabled template, in order:

1. A `done` run ticket without a `## Step exit failure` record is a leftover:
   it is deleted (and its removal published with the sweep's state commit).
2. Any other run ticket, in any status, is an open run: skip, notify, and log
   `skipped (open run (<status>))`. Nothing is resumed, replaced or reactivated.
3. A period already serviced is not due (no outcome line).
4. Otherwise the run ticket is created, `serviced_period:` written, and the
   run launched ([run lifecycle](../SKILL.md#run-lifecycle)).

Launches are sequential, most-overdue first. The sweep prints a scan table
before launching.

## Variants

`coga recurring` scans the current checkout. `--all <path>` discovers workspaces
and scans each one in its own checkout. `--force` ignores the schedule and
`serviced_period:`, never an open run. `coga recurring launch <name>` runs a
named template for the current period, refused only by an open run.
`--interactive` uses attended conduct for agent work.

## Admission

The scan reads local templates, tickets and each template's `## Recurring`
section. Without a terminal, deterministic steps run and agent phases are
refused: a template that needs an agent before any `ticket.py` is skipped
with a `skipped (<reason>)` line, and a run whose `ticket.py` leaves an agent
step open is blocked with that reason.

## Failures and exit code

A checkout that runs cannot publish from (off the base branch, or a base
ahead of or diverged from its remote) refuses the whole sweep or named launch
before anything is created. It exits 2, sends one alert, and runs no autofix
([checkout check](../../git/SKILL.md#recurring-step-scripts)).

One template's failure never cancels the rest: the sweep records it and runs
every later due template. A template that cannot be scanned or created
(`## Template errors`: unloadable, malformed or unmigrated state, failed
create) logs `failed (<reason>)` and is named on stderr, in the alert and in
`problems:`. A run left blocked logs `failed (the runner blocked it:
<reason>)`. The sweep and a named launch exit 2 when any template was
skipped, refused or failed, or when the state commit could not be published;
otherwise 0. The [autofix](../autofix/SKILL.md) loop runs afterwards without
changing the exit code.
