---
name: coga/notifications/producers
description: The reviewed inventory of which Coga events post live, post as outcomes, or stay silent, and the destination each one uses.
---

# Notification producers

Which events reach the channel. Surfaces and destinations, and what happens
when a post fails, are defined in [`coga/notifications`](../SKILL.md).

## Live surface

| Event | Destination |
| --- | --- |
| `coga block` blocker, owner named | flow |
| Blocker reminder | flow |
| `recurring/blocker-checks` answer to one ask, to the target owner, after the write; a delivery miss only warns ([job contract](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-checks/ticket.md)) | flow |
| `coga slack` FYI (the editable `bootstrap/slack` script; never a completion signal) | flow; important with `--important` |
| `coga bump --message` FYI | flow |
| A task ticket's `ticket.py` or workflow step script exits non-zero (“script failed”) | flow by default, important when the caller sets `failure_important` (recurring and megalaunch) |
| Completed period failed to advance declared state | important |
| Dream validate-drift summary | flow |
| `recurring/blackboard-size` weekly FYI listing blackboards over the size threshold, only when one is flagged ([job contract](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blackboard-size/ticket.md)); a delivery miss only warns | flow |
| Megalaunch drain summary (non-empty) | flow |

Downstream reminder sweeps built on `src/coga/reminders.py` post their alerts
through the `coga slack` command, so they ride that row.

Launching a ticket does not post: starting a step is not a status change.

## Outcome surface

| Event | Destination |
| --- | --- |
| `coga mark done` or a final-step `coga bump`, including completions with no PR | flow |
| `coga mark canceled`, with its required reason | flow |
| Templates a recurring scan skipped: parse, state or create failures and agent templates refused because no agent can run (for example, no TTY) | important |
| A recurring template skipped for an open run, on every sweep until the run is finished, canceled or deleted | important |
| A recurring run the runner blocked (same write as `coga block`) | flow |
| A recurring worktree that could not be created, or a recurring push that did not publish | important |

Merging a PR outside a closing workflow step leaves its ticket open. The
owner can close it with the final bump or `coga mark done`.

## Silent

`coga create` and `coga ticket`; launch preparation;
message-less intermediate `bump`; successful recurring creates; `coga retire`;
and the `resolve-conflicts` template, whose own period task emits nothing
while its bootstrap delegate posts one roll-up through `coga slack` and then
ends with the silent
`coga mark done bootstrap/<name>` ([coga/cli](../../cli/SKILL.md#stateless-command-completion)).

The [blocker-reminders template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md) owns reminder eligibility,
recovery guidance and its one-attempt watermark.
