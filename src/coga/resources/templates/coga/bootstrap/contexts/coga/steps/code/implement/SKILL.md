---
name: coga/steps/code/implement
description: Implement and verify the change on the ticket branch.
---

1. Read the ticket, its contexts and the recorded Git fields under `## Dev`.
   Follow `coga/git`. The workflow's `enter` script has switched to the
   recorded branch; if `branch:` is missing or HEAD is elsewhere, stop and
   report it rather than opening a branch by hand.
   When adding codebase facts to `## Context`, cite the module and symbol
   and describe how it affects the ticket.
2. Implement the requested behavior and update its canonical documentation.
   Keep the change scoped to the ticket. If you find an unrelated bug, do
   not fix it here: record its symptom, affected code and evidence on the
   blackboard, or file it with `coga create` and link it from the handoff.
   Use repo-native tests and supporting fixtures. Run the repo's required
   checks and retain their actual commands and results.
3. Commit the implementation, without `coga/tasks/**` or `coga/log/**`:
   ticket state lives on the base, and the workflow's `exit` script
   publishes it there. Reconcile with the base: on a workflow with
   `enter: git/ticket-enter`, run the local or packaged
   `git/ticket-enter/run.py rebase` with the ticket environment, which keeps
   the live ticket across the rebase; otherwise fetch the recorded remote
   and rebase. Preserve unique changes and repeat checks after rebasing.
   When every deliverable lives under `coga/tasks/**`, there is nothing to
   commit: say so in the handoff, and put any decision the owner still owes
   on the blackboard. The PR step will close the ticket with no PR
   ([coga/git](../../../git/SKILL.md#branch-to-merge)).
4. Record the actual implementing agent, tested head, diff base, check
   receipts and review-depth rationale in the live ticket's `## PR`.
   Follow `coga/pr-publication/preparation` for the schema. Name any
   limitations, deviations and remaining work in the handoff.
5. Bump when the work and handoff are ready.

If every requirement has already landed, record evidence for each under
`## Already satisfied` and close with `coga mark done`. File any remaining
obligations first. Resolve ambiguous findings through session conduct.
