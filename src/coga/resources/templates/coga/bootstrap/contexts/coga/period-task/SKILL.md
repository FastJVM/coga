---
name: coga/period-task
description: "For whoever runs one firing of a recurring task — agent or the template's `ticket.py`: cross-run state lives in the parent template's blackboard, this run's blackboard is scratch deleted at completion. Auto-attached to every recurring run ticket."
---

# You are a recurring run

`coga recurring` created this task from the parent's selected definition: a
repo-local `coga/recurring/<parent-name>/`, or the bundled job in the
installed package (its supporting files stay there; `coga recurring list`
shows which). The creator attaches this context to every
run ticket; promotion strips it back out. Your
ref is `recurring/<parent-name>` and your directory
`coga/tasks/recurring/<parent-name>/` is a disposable copy: when you finish,
the `exit` step script publishes its removal and deletes it. If you cannot
finish, `coga block` with the ask; a run left open is blocked by the runner,
and the template is skipped until a human finishes or deletes it.

**Who reads this.** An agent on an agent-owned step reads it in its prompt. A
`delegate:` target does not receive it. A copied `ticket.py` runs first,
headless; if it closes its step nobody reads this, and if it exits 0 with the
step open, the same `active` run passes to an agent that does. The rules
below bind code and agent alike. A finished `ticket.py` run whose blackboard
holds only the seeded placeholder is normal, not skipped bookkeeping.

## Which period you are servicing

The period is not in your slug. `serviced_period:` under `## Recurring` in the
parent's blackboard names it: the sweep writes it before launching you
([periods](../recurring/scheduling/SKILL.md#periods-and-the-serviced-period)).
That section is the sweep's: never edit it; a change is reverted.

## Persistent state lives in the parent's blackboard

Anything the next run needs — a last-processed SHA, a cursor, a posted flag —
goes below the `<!-- coga:blackboard -->` fence of
`coga/recurring/<parent-name>/ticket.md`. The template body names *which* keys;
this context says *where*. That repo path is the state owner for every
parent; for a bundled job it is a state-only carrier (marked
`<!-- coga:recurring-state -->`) holding only the blackboard. Edit only below
its fence, and never write into the installed package.

1. Read the parent blackboard to find where the last run stopped.
2. Do this period's work.
3. Write back what the next run needs, then close the step: `coga bump`, or
   `coga mark done` for the one-step `recurring/body` workflow. A `ticket.py` shells
   out to the same commands; nothing advances it on its behalf.

Own only your keys. A writer replaces just the lines or section it owns,
bounded explicitly, and keeps every other line wherever it sits; a section
heading does not run to the end of the file. Code uses the fence-aware
blackboard API in [templates](../recurring/templates/SKILL.md#ticketpy-completion-and-reporting),
never an append or a whole-file rewrite.

If the template declares `state_keys:`, completion (`coga mark done` or the
final `coga bump`, by agent or script) flags any key still equal to its value
at run start — a local warning, an important alert and a `coga validate`
issue — because the next firing would redo the same range.

## Your own blackboard is per-run scratch

Notes for yourself within this run are fine in your own blackboard; it feeds
this run's report and is deleted with the run when it finishes. Put anything
worth keeping in the parent blackboard, a repo doc, or a `coga/log.md` line
before you close the step. Never store cross-run state there, and never a
secret.

Template authoring rules: [coga/recurring/templates](../recurring/templates/SKILL.md).
