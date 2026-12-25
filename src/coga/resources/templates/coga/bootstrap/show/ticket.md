---
title: Show a ticket
---

## Description

`coga show` is a default alias to `launch --read-only bootstrap/show --`.
Launch executes the sibling `ticket.py` with trailing arguments, including
`--help`. This command has no agent phase, workflow, task or blackboard.

Render a uniquely resolved task or bootstrap ticket, in this order:

1. **Fields.** Every frontmatter field, the derived operator, validation
   findings for this ticket (or `clean`), and the frozen workflow with its
   current step marked. Findings do not change the exit code.
2. **History.** Every event, oldest first, in full: the ticket's `events.log`
   and its matching session-log lines. A session record prints as a summary of
   agent, model, step, exit kind and elapsed time. A session that did not
   complete, or whose usage is unknown, also prints its outcome and the
   recorded reason and failure text. Failure details remain visible when
   the outcome status is absent.
3. **Usage.** Sessions and token counts per step, per agent and model, and in
   total, over the sessions History shows. The event time determines which
   sessions count even if a record's own timestamp is invalid. When some usage is unknown it says
   how many sessions, since the totals are then a minimum.
4. **Text.** Each `##` section, then the blackboard, rendered as Markdown. The
   guide comment is hidden. Text above the first `##` appears under `Text`.

Bootstrap targets have no derived operator, validation line, live
`events.log` or blackboard. Read files directly for scripting.

Missing or ambiguous targets, frontmatter that does not parse, and a task
without exactly one blackboard fence exit 2 with the error and no report.

Successful reports exit 0; argument and configuration errors exit 2. The
read-only invocation needs existing valid configuration, but no configured
user, agent, TTY or network. Streams pass through; aliases announce their
expansion on stderr. The effects boundary belongs to
[coga/launch](context:coga/launch); report behavior belongs here and in
`ticket.py`. Copy this entire directory to `coga/bootstrap/show/` to
customize the report locally. A local definition wins over the wheel and
stops receiving upstream changes until removed or reconciled by its owner.
Shared core APIs remain imports; no report imports another report.

## Context

Related operator guidance: [coga/tickets/authoring](context:coga/tickets/authoring).
