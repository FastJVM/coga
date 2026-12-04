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
| `coga slack` FYI (the editable `bootstrap/slack` script; never a completion signal) | flow; important with `--important` |
| `coga bump --message` FYI | flow |
| Recurring `ticket.py` exits non-zero | important |
| Completed period failed to advance declared state | important |
| Dream validate-drift summary | flow |
| `recurring/blackboard-size` weekly FYI listing blackboards over the size threshold, only when one is flagged ([job contract](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blackboard-size/ticket.md)); a delivery miss only warns | flow |
| Megalaunch drain summary (non-empty) | flow |
| `recurring/phone-home` weekly snapshot receipt ([job contract](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/phone-home/ticket.md)); a delivery miss stays off `coga/log.md` | flow |
| Autofix filed a ticket for a problem run (failed, silently idle, or with recorded errors) | flow |

Downstream reminder sweeps built on `src/coga/reminders.py` post their alerts
through the `coga slack` command, so they ride that row.

Launching a ticket does not post: starting a step is not a status change.

## Outcome surface

| Event | Destination |
| --- | --- |
| `coga mark done` or a final-step `coga bump`, including completions with no PR | flow |
| `coga mark canceled`, with its required reason | flow |
| Templates a recurring scan skipped: parse failures and agent templates refused because no agent can run (for example, no TTY) | important |
| Watchdog timeout pause | important |
| Re-escalation of each already-watchdog-paused task on every later sweep, until it completes | important |

`coga status` is read-only and never closes tickets; no sweep marks a ticket
`done` automatically, so a merge outside a closing workflow step needs the
owner's final bump or `coga mark done`. Manual pauses and non-timeout pauses are
silent. Resume a watchdog-paused task with `coga launch <slug>`; its
successful completion stops the re-escalations.

## Silent

`coga create` and `coga ticket`; `mark active`; manual `mark paused`;
message-less intermediate `bump`; successful recurring creates; `coga retire`; the
skill-update template (its PR is the
notification); and the `resolve-conflicts` and `address-pr-comments`
templates, whose own period tasks emit nothing while their bootstrap
delegates post one roll-up through `coga slack` and then end with the silent
`coga mark done bootstrap/<name>` ([coga/cli](../../cli/SKILL.md#stateless-command-completion)).

The [blocker-reminders template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md) owns reminder eligibility,
recovery guidance and its one-attempt watermark.
