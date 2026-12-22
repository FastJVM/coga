---
name: coga/recurring/templates
description: How to author a recurring template by hand — fields, parking, the template-to-run transform, first-firing behavior, cross-run state surfaces, and the ticket.py completion and reporting contract.
---

# Recurring templates

A local definition lives at `coga/recurring/<name>/ticket.md`. Bundled definitions
ship under `templates/coga/recurring/<name>/`. A run copies the ticket and
its reserved script. Link supporting runbooks at their template location.
[Knowledge ownership](../../knowledge/SKILL.md)

## Selection and state

Scans, named launches, listing, status and validation share one catalog of
definition origins, selection status and repo-local state directories.

Activation is chosen in the repo-owned `coga/recurring/jobs.toml`:

```toml
[jobs]
dream = true          # local definition if present, else the bundled one
autofix = false       # disabled: local or bundled
```

- `true` enables the local definition if present, otherwise the bundled one;
  a `true` entry naming no definition is an error.
- `false` disables either. A sweep (including `--force`) does not schedule
  it and a named `coga recurring launch` refuses with the path and remedy.
  An already materialized period keeps its ordinary lifecycle.
- No entry (or no file): a local definition keeps today's activation; a
  bundled-only job is available but not selected. A job added by a package
  upgrade therefore stays off until selected. State alone never selects.
- Invalid TOML, unknown keys, invalid names, non-boolean values and
  unreadable selection files (including dangling links) are configuration
  errors, reported rather than guessed. A broken selection never restores
  local-only activation.
- A parked `_name/` parks the job, bundled fallback included, regardless of
  selection; its state moves with the directory. An active local definition
  beside a parked one, or state in both, is an ambiguous configuration and is
  reported.

`coga init` writes the file once for a fresh repo; nothing refreshes it. An
existing repo keeps working unchanged after an upgrade; to move its stock
copies onto the package, follow the reviewed
[migration and rollback procedure](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md).

**Resolution is by artifact, not by merging text.** A local definition owns
its whole directory. A local `ticket.md` never inherits a packaged
`ticket.py`, so copy every sibling a customized job needs. A package-backed job keeps only a **state-only
carrier** at `coga/recurring/<name>/ticket.md`:

```markdown
---
{}
---
<!-- coga:recurring-state -->

<!-- coga:blackboard -->
...saved blackboard...
```

The marker requires the exact carrier header and one fence. Only runtime
state (currently `retires.md`) may sit next to it. A script or runbook
beside a carrier is an incomplete fork. Empty and cache-only directories
count as absent. The first admitted run exclusively creates the carrier
from the packaged blackboard before snapshotting `state_keys`. Existing
state, including an empty blackboard, survives upgrades. Read-only
commands never seed it. A local definition holds state below its own fence.
An absent or repeated fence requires repair. [State publication](../SKILL.md#publication)

## Fields

- `schedule` — required 5-field cron. Missing or malformed: the sweep skips the
  template with a warning and a summary entry; `coga validate` reports
  `invalid-recurring-schedule`.
- For sweep admission, a template is scripted if it has a sibling `ticket.py`
  or its workflow's first step has a `run:` that resolves to a script file.
  Otherwise the sweep treats it as agent-backed. There is no `mode:` field.
  A leftover `recipe:` key is inert. A `ticket.py` template's
  step still says `assignee: agent` — that is the agent a hybrid run falls
  through to, not an error.
- `scope` — removed. Every template is an ordinary repo job on one host.
  `scope: clone` is a template error; a leftover `scope: repo` is inert and
  `coga validate` reports it as `obsolete-key`.
- `delegate: bootstrap/<name>` — optional, mutually exclusive with `ticket.py`;
  see [delegation](../delegation/SKILL.md).
- `workflow` defaults to the one-step `recurring/body`. A custom workflow
  may use any resolvable steps, except the branch enter/exit pair. Add the
  [recurring step scripts](../../git/step-scripts/SKILL.md#recurring-step-scripts) so a
  finished run is deleted; the recurring worktree's push publishes it.
- `title` defaults to the humanized job name. Runs inherit `owner`, `agent`,
  `contexts` and `secrets`. Omit owner and agent in portable definitions
  to use repo defaults. An unknown agent prevents creation.
- `run_when_inactive` defaults to false. Set it to true for a job that must
  run in a dormant repo, such as maintenance. Other values are errors.
  [Inactivity gate](../scheduling/inactivity/SKILL.md)

- `state_keys` — list of parent-blackboard keys a run must advance (see
  [coga/period-task](../../period-task/SKILL.md)).
- Rejected: top-level `slug`, `human`, `assignee`, `watchers`, and the
  run-ticket keys `status`, `step` and `created`, which each firing's task
  creator sets (`bad-recurring-template`, before any period is created or
  reused). A
  leftover `period_generation` or `launch_generation` on a ticket earns
  validate's `obsolete-key` warning.

## The template-to-run transform

Each firing goes through the ordinary task creator. It:

- creates directory-form at `recurring/<name>` straight to `status: active`,
  freezing the workflow and selecting the main agent as launch preparation would;
- copies the body above the fence verbatim and starts a fresh blackboard. Only
  `## Description` and `## Context` are composed into the prompt, so keep every
  other heading in the run instructions at `###`; a stray top-level `## `
  ends the Description there (one inside a fenced example is text, not a
  heading);
- appends `coga/period-task` to `contexts:` (idempotently, always);
- freezes `delegate:`;
- copies only the reserved `ticket.py` from the selected definition; other
  siblings stay with the definition (the package's directory for a bundled
  job), so instructions name supporting files by their resolved location.
  A bundled job's period copies the installed package's file, so after a
  wheel upgrade the next period runs the new code while existing periods keep
  their frozen copy ([coga/edge-code](../../edge-code/SKILL.md#upgrades));
- writes a `state_keys` snapshot when keys are declared;
- records the period in the template's `serviced_period:` once the run ticket
  is complete; a failure at any step deletes the partial run.

Repo extension-field values are not copied into a run ticket; put procedure
contexts on workflow steps ([coga/workflows](../../workflows/SKILL.md)).
`coga validate` resolves every step context of each template and compiles its `ticket.py` before a period
exists.

## Authoring

Write templates by hand; no command creates one.

1. Create `coga/recurring/<name>/ticket.md`. The name starts with a letter
   or digit and holds only letters, digits, `.`, `_` and `-`; `coga validate`
   reports any other directory as `invalid-recurring-name`. Give the fields
   above. Name the `workflow` by name; never paste a frozen snapshot. Leave
   `coga/period-task` out of `contexts`, since each firing appends it.
2. The body above the fence is the template: each run gets a verbatim copy.
   Below the fence, keep only cross-run state. Start it empty when the
   template comes from a task.
3. Put supporting files beside `ticket.md`. When copying a task's
   attachments, skip `.state-snapshot.json` and `events.log`.
4. Run `coga validate`, then commit the directory like any other repo
   definition; Coga's session publish does not carry it.
5. If the template came from a task, finish that task with the normal
   commands: `coga retire` or `coga delete`.

## First firing is retroactive

The first sweep services the last firing strictly before now. For example, an
annual March job enabled in September runs immediately. To defer it, keep
it parked until the intended firing or check the period in the job body.
[Scheduling](../scheduling/SKILL.md#periods-and-the-serviced-period)

## Cross-run state surfaces

Keep durable output on the template blackboard, in the recognized runtime
file `retires.md`, or as a one-line audit entry. The sweep owns the entire
`## Recurring` section. Store job cursors outside that section.
[Run scratch and parent state](../../period-task/SKILL.md)

## `ticket.py` completion and reporting

The script runs as `[sys.executable, "<task>/ticket.py"]` with no operands and
must close its own step: shell out to `coga bump` / `coga mark done` (via
`python -m coga.cli`, not the Typer function), or `coga block` for a missing
prerequisite. Chaining is specified in [coga/script-tickets](../../script-tickets/SKILL.md).

- Closing the final step deletes the run without starting an agent.
- On a nonzero exit, the runner blocks an unfinished run with the ask
  `ticket.py exited <n>`. If the script wrote a stderr report, the ask
  appends `: <failure line>` using the last nonempty line recorded in
  `events.log`, typically the exception line of a traceback.
- **Exit 0 with the step open hands the same run to an agent.** A sweep
  without a terminal refuses that handoff and blocks the run. Use
  `coga block` to record a missing prerequisite as the ask.

A blocked run retains its blackboard for diagnosis. A finished run is
deleted. Registered recipes record failures under `## Recipe Failure`.
Edge workers use `runner.run_entry` for failure reporting and a final
bump when invoked as their own scheduled script. Manual and Dream
invocations never bump. [Script environment](../../script-tickets/SKILL.md)

A script writes either blackboard through the fence-aware API only:
`coga.taskfile.read_blackboard` / `replace_blackboard`, or
`coga.blackboard.append_blackboard_report` / `append_to_section` — never
`open(path, "a")` or a whole-file rewrite. Pass the captured `expected_bytes`
to detect concurrent change, preserve the region's leading newline, and if the
file ends at the fence with no newline, start your text with one (those helpers
do not add it). Own only your keys ([coga/period-task](../../period-task/SKILL.md));
test both orderings and repeated alternating writes against the other writers.
