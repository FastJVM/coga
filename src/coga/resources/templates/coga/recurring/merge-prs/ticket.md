---
schedule: "0 7 * * *"
schedule_comment: "Daily at 7am — address, verify, review and merge every open PR"
title: "Address, verify, review and merge open PRs"
# Leave routing empty so each repository supplies its owner and agent defaults.
owner:
agent:
delegate: bootstrap/merge-prs
# `delegate:` keeps this template agent-backed for admission — a headless
# sweep refuses it before the period task exists — while `coga recurring`
# launches the bootstrap target directly in the operator's terminal, under the
# sweep's idle/max-session liveness bounds. No agent session runs on the
# period task itself, so nothing here shells out to a nested `coga launch`.
# No `workflow:` on purpose: a delegated period is bounded to one agent step,
# and the default `recurring/body` is exactly that shape.
---

## Description

Run the stateless `coga merge-prs` command once a day, so every open PR is
taken as far as it can go within a day: review comments addressed, the head
verified and reviewed, and the PR merged once both pass.

This recurring entry owns only the schedule. The command ticket under
`bootstrap/merge-prs` owns the operation: enumerate open PRs targeting `main`,
skip those whose owning ticket is still working, address unresolved threads and
unanswered comments from any author with the reply marker that keeps the next
day's sweep from answering itself, push under an exact lease, run the
repository's required checks, review the change, merge it the way
`code/merge-pr` does or leave a verdict comment, run `coga close-merged`, print
one line per PR, and post the final Slack roll-up.

The `delegate:` field above is the whole delegation. Creation freezes it into
the run ticket, so sweeps, named retries, and direct
`coga launch recurring/merge-prs` never consult mutable template dispatch. The
runner launches `bootstrap/merge-prs` in-process (honouring the sweep's
`--agent` override and selected queue session conduct), and marks the run
`done` after the delegated command emits its scoped completion sentinel. How a
delegated period is preflighted, started locally, completed on the done signal,
and kept for retry after a failed run is part of the `delegate` contract in the
`coga/recurring/delegation` context, shared with `recurring/resolve-conflicts`.

Because the delegated run is an agent launch, a cron-driven headless
`coga recurring` skips this template with a warning. It runs under an attended
sweep or an explicit `coga recurring launch merge-prs`, and every attended
sweep on a new day opens one agent session that inspects every open PR. This
template covers **open PRs only**; rebasing a conflicting PR stays with
`resolve-conflicts`. For an on-demand run, or to scope one PR, call
`coga merge-prs [PR]` directly instead of forcing this recurring template.

<!-- coga:blackboard -->

`coga recurring` keeps the serviced-period high-water mark in this
template's `## Recurring` section. Run results remain stateless: stdout, the
PR comments, and the command's one-line Slack roll-up, never this blackboard.
