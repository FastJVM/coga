---
name: coga/recurring/delegation
description: The `delegate:` contract — a recurring period serviced by one in-process bootstrap agent launch, its frozen dispatch, one-step workflow bound, sentinel completion, and why a template never shells out to a nested `coga launch`.
---

# Recurring delegation

`delegate: bootstrap/<name>` on a template declares *which* stateless bootstrap
target an agent period hands its work to — something no file's presence can
express. It does not choose deterministic versus agent execution; that stays
deduced from `ticket.py`, and the two are mutually exclusive.

## Why delegate instead of a nested launch

A template whose work is "run another Coga command" must declare `delegate:`,
never have its agent shell out to `coga launch`. An agent's tool subprocess has
no TTY on stdin or stdout, so a nested agent launch exits 2; faking a terminal
(`script -qec …`) is not sanctioned. With `delegate:` the sweep itself launches
the target in the operator's terminal — under the sweep's `--agent` override,
queue session conduct and liveness and session bounds — and keeps the period's
lifecycle bookkeeping, with no wrapper session in between.

## Rules

A materialized period freezes a stateless agent-backed `bootstrap/<name>`
target. Deterministic phases belong in a workflow script or `ticket.py`.
The delegated workflow has one agent-held step and no completion gate.
The caller checks recurring ownership, enters the period step, prepares
the period and logs `starting delegate` before checking the bootstrap
agent. A refusal leaves the preparation in place. The period stays active
for retry or the sweep blocks it with the reason.

Ordinary launch, the recurring runner and megalaunch all run the frozen
target through the [same launch rule](../../launch/SKILL.md#the-step-chain).
Megalaunch charges the period’s time budget. Only the bootstrap agent’s
done signal completes the period and runs its exit hook. A clean exit
without that signal, a crash or a timeout leaves the period unfinished.
At wrap-up an unfinished delegate reports progress and withholds done.
