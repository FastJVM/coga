---
name: coga/edge-code
description: Packaged ticket and workflow-script code, where it lives, how to fork it, and what a wheel upgrade changes.
---

# Packaged ticket and workflow-script code

## Where packaged code lives

Coga's edge code ships in the `coga` wheel beside the definition that owns it:

- a command ticket's or recurring job's `ticket.py` (for example
  `bootstrap/megalaunch/ticket.py`, `recurring/trim-log/ticket.py`);
- a workflow step script's `run.py` and helpers under
  `bootstrap/workflows/_scripts/<ref>/` (for example
  `bootstrap/workflows/_scripts/git/ticket-enter/run.py`);
- a recurring job's helper scripts beside its definition (for example Dream's
  `recurring/dream/validate-drift/run.py` worker).

The Git step scripts share one library, `bootstrap/workflows/_scripts/git/_lib/`.
It is not a step script and is never composed. Each Git script finds it with
`coga.paths.script_library("git/_lib")`.

Code that is not beside an owner lives in Coga's core. Core never imports
packaged ticket or script code; it only runs those files as subprocesses.

Ordinary Python attachments run only when instructions invoke them
explicitly. Only the reserved `ticket.py` runs automatically and is copied
into recurring periods. There is no general dispatcher or other attachment
discovery or copying.

## Local-first resolution

A command ticket, recurring definition or workflow script directory resolves
local-first. A local directory replaces the packaged one **as a whole**,
never file by file: a local `coga/workflows/_scripts/git/_lib/` replaces the packaged
library for every Git script, and a local `coga/bootstrap/<name>/` replaces
the whole packaged command ticket.

## Forking

A fork is a full copy of the packaged directory into the repository's Coga
root:

| Owner | Packaged directory | Local copy |
| --- | --- | --- |
| Command ticket | `bootstrap/<name>/` | `coga/bootstrap/<name>/` |
| Recurring definition | `recurring/<name>/` | `coga/recurring/<name>/` |
| Workflow script directory, including `git/_lib` | `bootstrap/workflows/_scripts/<ref>/` | `coga/workflows/_scripts/<ref>/` |

Copy every file, then edit the copy. Locate the packaged directory with the
interpreter that runs `coga`, without running the code:

```python
from pathlib import Path
from shutil import copytree, ignore_patterns
from coga.paths import packaged_template_path

src = packaged_template_path("bootstrap", "megalaunch")  # or "recurring", "<name>"; or "bootstrap", "workflows", "_scripts", "git", "_lib"
copytree(src, Path("coga/bootstrap/megalaunch"), ignore=ignore_patterns("__pycache__"))
```

Run from the host repo root and adjust the destination for a root-layout
Coga OS. A recurring fork is a full local definition: `ticket.md`, its
siblings and any `ticket.py`. A lone `ticket.py` beside a state-only carrier is
an incomplete fork; it is reported and refused, not inherited.

Keep a fork compatible with the core it imports. A script with optional
dependencies keeps its installation instructions in the `README.md` beside it.

## Upgrades

A local copy freezes its implementation. Wheel upgrades never overwrite,
merge or bypass it, and it stops receiving upstream fixes. Remove a reviewed
command, recurring or script override to resume using the packaged directory. For a
recurring job, retain its selection and convert its current blackboard to a
state carrier so the serviced period and other saved state survive. Follow
the [recurring definition migration](../recurring/templates/package-definitions-migration.md#4-convert-reviewed-parents).

Recurring periods freeze their own script. When a period is created, it
copies the `ticket.py` of the definition in effect: the installed packaged
file for a package-backed job, or the local definition's file for a fork. After
a wheel upgrade the next period runs the new code; existing periods keep their
frozen copy. A period's `ticket.py` is a frozen copy, not a fork.

Installing a wheel does not discover or rewrite repositories, and running
processes are not promised hot upgrades. Retain the exact wheel artifact and
repo revision for reproducibility; a version string alone cannot distinguish
unreleased main-branch builds.

The [upgrade procedures](edge-code-upgrades.md) hold the reviewed
procedures for repositories carrying older copies or shims.

## Audit retention adoption

Fresh init selects the weekly trim-log job with default-on 30-day retention.
A wheel upgrade alone enables no new schedule in an existing repo. After
upgrading every writer, run trim-log's `ticket.py --install` with the
upgraded CLI's interpreter to record the selection in `recurring/jobs.toml`. Follow the
[adoption and recovery guide](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/trim-log/operations.md)
for the exact command and the checks for local customizations and parked jobs.

## Forking the megalaunch command

`bootstrap/megalaunch/ticket.py` holds the complete queue policy. Copy the
directory as above, then edit selection, ordering, budgets or summary locally
and invoke the same aliases.

## Forking the slack command

Copy `bootstrap/slack/` as above, then edit operands, message format or route
selection in its `ticket.py`. The fork must keep the help-marker refusal
([coga/script-tickets](../script-tickets/SKILL.md#stateless-command-help-and-interrupts)).
A forked FYI cannot complete a session: script isolation clears the done
sentinel, and stateless completion stays `coga mark done bootstrap/<name>`.

## Forking ticket authoring

The default-agent override in [coga/tickets/authoring](../tickets/authoring/SKILL.md)
is itself a copy of `bootstrap/ticket/`, so its `ticket.py` is frozen like any
fork. To change the procedure, edit that copied `ticket.py`. Keep the help
and read-only guards and the exact-pick behavior if the fork still serves
megalaunch.
