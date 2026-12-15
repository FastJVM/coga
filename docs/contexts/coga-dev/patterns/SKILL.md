---
name: coga-dev/patterns
description: Rules of thumb for composing a new feature from Coga's core primitives when it collects events, carries state across runs, or changes state others need to know about, without hidden state, hidden queues, or unsafe concurrent writes.
---

# Coga patterns

Compositions of the core primitives (`coga/architecture`) recur often enough
to be worth naming, so a new feature reaches for the established shape instead
of re-deriving it — or inventing a hidden `.queue` dotfile that breaks Coga's
durable-file model (`coga/architecture`).

## Rules of thumb for a new composition

- **Keep work visible.** Follow the [Coga filesystem policy](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md#keep-work-visible)
  for product and development files. Keep durable state under the
  Coga root in human-readable, Git-tracked files that people can open mid-run.
  [Coga's design principles](../principles/SKILL.md#principles) explain why.
- **No hidden queue.** Prefer posting or recording an event the moment it
  happens. Coga once batched outcomes into a daily digest spool and removed
  it (#786): at Coga's volume a queue only added a consumer, a drain step,
  and a class of drain/merge bugs. Add batching only when the live feed is
  demonstrably too noisy, and then as a visible file, not a service.
- **Capture at event time, not from history.** Record what happened when it
  fires, so nothing depends on reconstructing it from `git log`, and work
  that is done and deleted before a later reader runs is still accounted for.
  Session usage records in the event logs are the example (`coga/usage`).
- **Reuse the recurring machinery for the periodic half.** A scheduled
  reader is a `recurring/<job>/` template (`coga/recurring`) whose
  deterministic half is the reserved sibling `ticket.py`, with its cadence in
  `schedule:` frontmatter. The cadence is declared in the repo, but it is
  serviced only when an operator or an external scheduler runs
  `coga recurring`; Coga ships no daemon of its own.
- **Cross-run state lives beside the template, not in the period task.**
  `coga/recurring/<job>/` persists across runs; each run ticket is deleted
  when it finishes.
- **Stay correct by shape under concurrent writers.** Coga allows several
  processes and clones to write state at once. Atomic file replacement is
  crash-safety, not a lock. Give each writer its own file (one log per ticket
  and per session) or disjoint hunks, so nothing needs a line merge — see
  `coga-dev/internals/spool-merge`.

## Notifications for new commands

Print the local outcome before posting, so it stays visible if notification
fails. Choose the surface, destination, and preflight policy in
[notification internals](../internals/notifications/SKILL.md#adding-a-notifying-command).
