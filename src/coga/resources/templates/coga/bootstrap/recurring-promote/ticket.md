---
title: Promote a task to a recurring template
---

## Description

`coga promote-recurring` runs this stateless script ticket without an agent.
The default alias expands to `coga launch bootstrap/recurring-promote --`.
The trailing `--` passes command options to the script.

`coga promote-recurring <task> --schedule "<cron>" [--name <name>]` moves a task to `coga/recurring/<name>/ticket.md` —
also the "recurring from creation" path (`coga create`, write the body,
promote). The body above the fence travels verbatim; the blackboard resets to
cross-run state. Promotion drops `status`, `step`, and `created`. A frozen workflow
collapses to its name (none stays none); `title`, `owner`, `agent`, `contexts`
(minus `coga/period-task`), `secrets` and extension fields pass through.
Directory-form attachments are copied
except `.state-snapshot.json`. It refuses: an existing destination, a bad cron
or name (checked before anything moves), an unresolvable workflow, an invalid
status, a `blocked` task, and an `active` task past its first step. Stop any
session working on the ticket before promotion. The template is reloaded
before the source is deleted.

The command refuses a name already used by an effective local or bundled
definition. It records a promotion audit after removing the source. The
template, source removal, and audit are local filesystem changes. A cleanup
or deletion failure reports the affected paths. After a successful move it
warns about docs that still link to the source's old path; see
[the live-link warning](../contexts/coga/tickets/discovery/SKILL.md#live-link-warning).

To customize the procedure, copy this directory with `ticket.md`, `ticket.py`
and `promotion.py` into your workspace's `bootstrap/recurring-promote/`.
The complete local directory takes precedence over the installed definition.
