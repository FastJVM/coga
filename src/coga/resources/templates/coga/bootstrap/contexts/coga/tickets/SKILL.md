---
name: coga/tickets
description: The ticket file contract — frontmatter validation rules, who may write which part, the body regions that compose, and `owner:` reassignment and ticket relationships; task discovery and refs, and creating and authoring tickets, live in its leaves.
---

# Tickets

A ticket is one unit of work, git-backed while it lives and disposable once
done (what it taught moves into contexts): YAML frontmatter, a body, the fence
line `<!-- coga:blackboard -->`, then the blackboard region. The blackboard
writer's contract is [coga/blackboard](../blackboard/SKILL.md); status and
step movement are [coga/lifecycle](../lifecycle/SKILL.md).

New tickets carry a field guide as an HTML comment under `## Context`,
rendered from the `ticket.md` resource. It owns frontmatter and blackboard
field shapes; the rules below and in the base prompt hold whether or not a
ticket carries it.

## Leaves

- [coga/tickets/discovery](discovery/SKILL.md) — where tasks live, the
  one ticket shape (`<slug>/ticket.md`), parked and group directories, task refs, and
  deleting a task, and finding a retired task in Git.
- [coga/tickets/authoring](authoring/SKILL.md) — `coga create`, the guided
  `coga ticket` interview and its authoring agent, and `coga show`.

## Frontmatter validation

- A non-string `step` or an invalid role on the current step prevents
  operator resolution. Validation reports the problem and read views show
  an unresolved operator.
- A non-terminal task with a `step:` must have an `agent` naming a
  configured agent. Null, blank, unknown, or since-removed names fail
  validation. Whatever seeds `step:` (`coga create --workflow`, launch
  preparation, `coga bump` freezing a bare ref) fills an absent value with the
  configured default agent, so a stepless stub may omit it; default resolution
  is explained beside `default_agent` in the shipped `coga.toml`
  ([coga/configuration](../configuration/SKILL.md)).
- `contexts`, `secrets`: absence is empty and an empty list is not
  written. A malformed falsy value (`contexts:` null, `""`, `0`) stays on disk
  so validation names it.
- Removed keys are errors (validate kind `removed-ticket-field`). Every writer
  refuses such a ticket; there is no compatibility reader. Recurring templates
  reject them at load.
- `created` is the ticket's creation time, local and minute-precision in the
  same `YYYY-MM-DD HH:MM` form as event-log lines, written unquoted.
  The shared task creator writes it once. On an empty repo, `coga init`
  stamps the onboarding ticket when it copies the scaffold. The field is
  CLI-owned. Each recurring run gets its own creation time.
  Older tickets may omit it until `bootstrap/migrate` writes their earliest
  `coga/log.md` timestamp as `created:` ([coga/git](../git/SKILL.md#logs)).
  An undated ticket sorts last by age, subject to the
  [numbered group order](../megalaunch/SKILL.md#order) in megalaunch and
  `coga status --order-by created`. An invalid value fails validation
  (kind `invalid-created`). A date YAML itself cannot construct (`2026-02-30`) is `bad-frontmatter`.
- Extension fields are strings only, with no nesting and no canonical-name
  collisions. `coga validate` fails on a missing declared field or enum
  violation and only warns on an undeclared orphan key. Extensions reach
  prompts only as part of the ticket, not as a separate layer. A
  `[ticket.fields.<name>]` that names a canonical key stops config load; a
  repo upgrading with a `[ticket.fields.created]` extension renames it and
  moves its values to the new key on existing tickets.

**Who writes what.** Agents may edit `contexts` and the body sections, plus
the blackboard; every other frontmatter field belongs to CLI commands and
humans (base prompt). A specialized authoring context may grant an explicit
exception. A ticket directory's `events.log` is a reserved attachment
holding the ticket's event log ([coga/git](../git/SKILL.md#logs)); only CLI
commands write it, and agents never edit it. The retired `coga/log.md` is
written by no command; `bootstrap/migrate` deletes it.

## Body regions

Only `## Description`, `## Context`, and the live blackboard reach the agent
([coga/prompt-composition](../prompt-composition/SKILL.md)). Each section runs
to the next `##` line, so any other `##` above the fence is **uncomposed**: a
`## Acceptance Criteria` or `## Proposed Shape`, and equally a `## What broke`
written after Description prose, which also cuts that Description short.
Text before the first real `##` heading is also uncomposed, including the
entire body when it has no such heading. A `##` inside a code fence is text.

Relocate rather than add headings. Spec material (acceptance criteria,
proposed shape, out of scope, evidence) goes as `###` subsections under
`## Description`, background under `## Context`, and working notes below the
fence. Coga does not compose extra `##` sections.

The drop is not silent. `coga validate` warns `uncomposed-section` on every
non-terminal ticket, naming each omitted heading or preamble and the repair;
`coga launch` and `--prompt-report` print the same diagnostic. A nonempty
Description does not suppress the preamble warning. While a body has omitted
material, validate reports it instead of `empty-description`, because the
write-up is already on disk. Terminal tickets are exempt.

## Owner and relationships

`owner:` is the human of record: owner steps route to that person, megalaunch
filters by owner, and notifications mention them. Reassign with
`coga owner <slug> <name>`; it preserves status, step, and body, rejects blank
or unchanged names and terminal records, and writes an audit line without a
Slack post.

- Status never says whether a session is live, and Coga has no live-session
  registry, so stop any session working the ticket before reassigning it.
- A supervised session cannot reassign its own ticket.

Ticket-to-ticket relationships use the dependency and supersession
conventions in [coga/lifecycle](../lifecycle/SKILL.md), not
`dependencies:` or `superseded_by:` frontmatter. Successor-side "this blocks
X" prose is a human pointer, not machine-readable ordering.
