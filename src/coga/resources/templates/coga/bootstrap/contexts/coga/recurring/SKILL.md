---
name: coga/recurring
description: Overview of Coga's recurring system — templates, period tasks, the sweep commands, and which child topic owns each part; attaching it does not load the children.
---

# Recurring tasks

A recurring **template** is a ticket-format directory at `coga/recurring/<name>/` whose
`ticket.md` carries a `schedule:` cron. When a template is due, `coga recurring`
materializes one **period task** at the stable ref `recurring/<name>`
(`coga/tasks/recurring/<name>/`) and launches it through the ordinary task
lifecycle. The period is not in the slug; the serviced period is recorded in the
repo-global `coga/log.md` ([ledger](scheduling/SKILL.md#periods-and-the-serviced-period-ledger)).

That is the default `scope: repo`. A `scope: clone` template instead runs its
`ticket.py` once per period in every clone, with no period task, for work on
clone- or machine-local state such as local branches
([scheduling](scheduling/SKILL.md#repo-scope-and-clone-scope)).

Templates live outside `tasks/` on purpose: anything with a `ticket.md` under
`coga/tasks/` is a task, and a template has no `status:`, is never launched
directly, and survives across periods. The `tasks/recurring/` prefix marks a
period task as machine-generated and safe to reap and regenerate — which
licenses the scanner and Dream's retro pass to delete it without a PR. A
directory whose name starts with `_` is parked and ignored.

Coga installs no scheduler: point one cron entry at `coga recurring` (or
`--all <path>`). There is deliberately no separate headless runbook: unattended
operation is covered here and in [coga/secrets](../secrets/SKILL.md)
(service-account auth), and scheduling behavior is
[coga/recurring/scheduling](scheduling/SKILL.md).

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

Each period's step changes publish its ticket and serviced-period ledger
lines to the base remote through the
[recurring step scripts](../git/SKILL.md#recurring-step-scripts), so the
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
default aliases such as `coga dream`) fires one now; `coga recurring list`
inspects templates. If an enabled job has no local or packaged definition,
the scan and `coga validate` identify its entry in `recurring/jobs.toml`.
Remove that entry to stop selecting it. Validation also identifies unused
disabled entries and repo aliases that still launch a missing job. It checks
alias targets against local and bundled definitions even when `jobs.toml`
contains an invalid value.

`coga promote-recurring` creates a template from a task. What each spelling does is in
[scheduling](scheduling/SKILL.md#variants); flags are `coga recurring --help`'s.

## Where each part is specified

- [coga/recurring/templates](templates/SKILL.md) — template fields, parking,
  the template-to-period transform, promotion, cross-run state surfaces, the
  `ticket.py` authoring and reporting contract.
- [coga/recurring/scheduling](scheduling/SKILL.md) — period keys and the
  serviced-period ledger, repo and clone scope, sweep order (Dream last),
  status handling, the command variants and gates, TTY admission, unfinished
  runs and exit codes; its leaf [inactivity](scheduling/inactivity/SKILL.md)
  owns the repo-inactivity gate.
- [coga/recurring/delegation](delegation/SKILL.md) — `delegate:` periods
  serviced by one bootstrap agent launch; never a nested `coga launch`.
- [coga/recurring/autofix](autofix/SKILL.md) — the post-sweep run record,
  one-shot analyst, autofix tickets, and template-damage detection.
- [coga/period-task](../period-task/SKILL.md) — the small context the creator
  attaches to every period task: parent-blackboard state versus per-run scratch.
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
