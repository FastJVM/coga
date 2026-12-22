---
name: coga/notifications
description: How Coga decides whether an event posts (surface) and where it lands (destination), where the channel is configured, how owners are pinged, what happens when a post fails, how to respond to a leaked webhook, and why there is no retry or digest.
---

# Notifications

Notifications are the sync point between asynchronous agents and the humans
approving, unblocking, or watching them. Slack is the supported channel.

## Surface and destination are separate decisions

- **Surface** — post or stay silent. Urgent events and explicit FYIs post
  live; ticket outcomes (`done`, `canceled`, recurring errors) post as
  outcomes. Everything else — ticket creation, launch preparation,
  message-less `bump`, successful recurring creates, launching a ticket — is
  silent; the [event logs](../git/SKILL.md#logs) and git are the record.
- **Destination** — the ordinary flow webhook (operating awareness, outcomes,
  aggregates) or the important webhook (a human must act; see
  `coga/important`).
- **Cadence** — every post is delivered live, one message per event. There is
  no digest, batch, or spool, so there is no fallback queue: an event either
  posts now or is silent. Importance picks where a delivered post goes, never
  when. Commits that reach `main` without a Done ticket are never announced;
  `git log` and GitHub are the record.

The event-by-event inventory is `coga/notifications/producers`. The explicit
FYI, `coga slack`, is the editable `bootstrap/slack` script ticket; it never
ends a session, even for a stateless `bootstrap/<name>` target.

## Configuration

The `--- Notification channels ---` comments in the shipped `coga.toml` own
the keys: opting in, `env:` webhook references, the important webhook, GIFs,
the owner-to-Slack-ID map, the local opt-out, and `coga validate
--check-slack`. Notifications are off in a fresh repo, even if its shell
exports `SLACK_WEBHOOK_URL`. Webhook URLs are
bearer tokens: commit only `env:` references (`coga/secrets`).

## Pinging the owner

Every post names the project. A post about a ticket also names its owner; a
repo-level post, such as a recurring scan summary, names none. The owner is the only addressee
— no watcher list, no cc trailer, no separate `--important` recipient. The
owner mapping documented in the shipped `coga.toml` determines whether the
owner is pinged or named in plain text.

## When a post fails

Once Slack is selected and enabled, an unresolved webhook or a delivery miss
(transport error, revoked webhook, non-2xx) is reported on stderr. Delivery
misses for a post about a ticket also get a `slack` line in its `events.log`.

An explicit send such as `coga slack` exits with status 1 when it cannot
post. An announcement of a transition already written — a block, a bump
FYI, done or canceled, recurring alerts — reports and
returns even when the webhook is missing. The markdown remains the source
of truth; a failed announcement does not undo the transition.

A terminal or `--message` bump, `mark done`, and `mark canceled` check
webhook configuration before changing the ticket. A missing webhook refuses
these invocations before the write; fix the configuration and retry the
refused command. Ordinary blocks and launches do not have that gate. An
important post with no `important_webhook` is never rerouted to flow.

Coga never prints a raw Slack error, since it would contain the webhook URL.
If a webhook URL or `/services/…` path ever appears in a diagnostic, treat it
as compromised: revoke or rotate it in Slack, confirming the leaked URL is
revoked, and inspect every reachable commit and other copies (forks,
clones, CI logs, caches). Revocation is the required remedy. Once revocation
is confirmed, redacting historical copies is optional cleanup at the owner's
direction. Preserve the append-only event logs (ticket
`events.log`, session and retired logs) during ordinary incident response; redacting
them requires an explicit owner-approved exception.
A redaction commit does not erase history; rewriting and force-pushing
published history is a separate destructive step that needs explicit,
coordinated approval and still cannot recall existing copies.

## No retry

`post` makes one attempt and never retries. A delayed FYI is stale relative
to local state; rerunning the command re-derives the message from current
state. Probe with `coga validate --check-slack` before a batch of work.

How the code implements these rules is in
[notification internals](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/notifications/SKILL.md),
for changing Coga only.
