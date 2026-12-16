---
name: coga/steps/direct/body
description: Single-step workflow body. The ticket's own body IS the spec — execute the phases it lays out in order, keep the blackboard current, and finish by marking the task done. Used by machine-authored tasks (Dream/recurring, retire) whose process lives in the ticket body rather than a multi-step workflow.
---

# Run the ticket body directly

This is a one-step workflow. There is no separate procedure telling you *what*
to do — **the ticket body is the spec**. Read it as the authoritative
instruction set for this run and execute it.

Use this when a task's process is fully described by its own body and does
not decompose into reusable workflow steps handed between roles. Dream (and
other workflow-less recurring templates) and retire tasks are the canonical
cases: each creates straight to `active` and carries an ordered phase list
in its `## Description`. Wrapping that body in a real one-step workflow is
what lets the task be launched, bumped, and validated like any other —
launch refuses a ticket without a workflow.

## How to do it

- **Treat the body as the dispatch contract.** Do exactly the phases it
  lists, in the order it lists them. Do not auto-discover other procedures,
  invent extra phases, or skip ahead. If the body says "stop and ask" on a
  precondition, stop and ask.
- **Honor the body's own stop/skip rules.** A phase that fails does not
  license a substitute — record the result and continue only with later
  phases whose inputs don't depend on the blocked one, exactly as the body
  directs.
- **Keep the blackboard current.** Capture decisions, findings, and any
  blocker as you go. This is a single step, so the blackboard is the only
  handoff if the run is relaunched. It does not outlive the ticket: a
  recurring run's blackboard is deleted with the run once it finishes. Put
  what must survive in the template's blackboard (its `state_keys`), a
  ticket, a pull request or a repo doc, never only here
  ([period-task](../../../period-task/SKILL.md#your-own-blackboard-is-per-run-scratch)).
- **Finish by marking the task done.** This is the workflow's only step, so
  there is no later step to bump into. When the body's work is complete,
  first file every open item the ticket or blackboard still records as its
  own ticket (`coga create`) and link it, since a closed ticket owns nothing
  (`coga/workflows`, "Obligations that outlast a merge"). Then run
  `coga mark done <slug>` (with a one-line `--message` summary). If the body
  specifies its own completion command, that command IS this instruction —
  follow it. If something prevents completion, escalate per your launch mode
  — ask the attending human, or `coga block` with a reason in a queue run;
  never stop silently.

## Product-code boundary

`direct/body` has no branch-push or PR step. Use it for work whose body owns
its complete side-effect and handoff contract, not for landing committed
product files. A ticket that produces code or other tracked product artifacts
belongs on a `code/*` workflow so its branch is pushed and reviewed before the
ticket finishes.

## What this step does NOT do

- It does not add process on top of the body. The body governs; this procedure
  only frames how to run it.
- It is not a license to improvise. If the body's phases don't fit the work,
  that's a ticket-shape problem to raise, not to route around.
