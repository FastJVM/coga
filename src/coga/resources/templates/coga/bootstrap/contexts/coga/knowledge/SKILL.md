---
name: coga/knowledge
description: The permanent authoring rule for Coga knowledge — which surface owns a fact, one owner per fact, links never load content, when to attach versus cite a topic, and the topic size review policy.
---

# Where knowledge lives

Every fact has exactly one owning file; when two copies disagree, the owner
is right. Choose the owner by what the knowledge is:

| Knowledge | Owner |
| --- | --- |
| Shared facts and contracts: behavior, invariants, edge cases, product intent used across capabilities | a local topic under the configured contexts root (`<ref>/SKILL.md`), or the package owner of a shipped topic |
| Reusable process: how to do a thing | a procedure context, attached by the workflow steps or tickets that follow it (such as the shipped `coga/steps/*`) |
| One ticket-defined capability's behavior and procedure | its command ticket (`bootstrap/<name>/ticket.md`) or recurring template (`recurring/<name>/ticket.md`) |
| Maintenance procedures specific to that capability | supporting files beside its persistent ticket, linked for reading when needed |
| Per-ticket field guide: a summary carried by new tickets that links the owning topics | inline ticket template (`src/coga/resources/ticket.md`) |
| One task's temporary working state | that ticket's blackboard ([coga/blackboard](../blackboard/SKILL.md)) |
| Execution history | the event logs (each ticket's `events.log`, `coga/log/`; [coga/git](../git/SKILL.md#logs)), written only by CLI commands |
| Dated evidence, completed investigations, archived proposals, and other retired history | the repo's dated archive, outside the contexts root |

Humans and agents read the same owning file. Do not keep a short agent
rendition beside a longer human one: that is two owners of one fact, and the
copies drift independently. For shared facts, pick the topic whose subject
already covers the neighbouring facts; when two fit, the more narrowly
attached one wins, because the fact then costs tokens only where it is needed.
Topics, prompt resources and code comments describe only the current model:
what changed and why belongs in the dated archive or commit history, never in
"no longer" or "was removed" text.

Durability alone does not make a document a context. Command tickets and
recurring templates persist; their individual executions and period tasks do
not. Keep a job's contract with the job: Dream owns its phase order. Extract shared facts or reusable procedures
into a context when other capabilities need them.

Facts and procedures are both contexts; keep them in separate topics. A fact
topic states what is true; a procedure context says how to do one job and
links the fact topics it relies on rather than restating them.

Keep maintenance instructions separate from instructions for each run. A
template may link a sibling runbook, but recurring creation copies only
`ticket.py`, not supporting Markdown. Name the persistent template path when
directing a period to a supporting file; do not assume it is beside that
period's ticket. Procedure contexts and runbooks remain readable documentation for humans.

An owner decision *not* to act ("we looked at X and chose not to do it") is
product intent, so it belongs with X's standing owner: the shared topic,
command ticket or recurring template, never only the temporary task that
recorded it. The lifecycle retires work tickets and period tasks; a decision
left in one gets re-raised. State what was declined, why, and what would reopen it.

Before deleting a ticket, [Retro](../../../../recurring/dream/retro-done-ticket.md#inbound-references)
removes durable live-tree references that only give provenance and pins to a
commit permalink those the reader needs.
Direct deletion with `coga delete`, including the path `coga retire` takes for
a done ticket, skips that repair: it only
[warns](../tickets/discovery/SKILL.md#live-link-warning) about live links. A permalink preserves the old ticket as a
historical reference. Point durable surfaces at the question's standing owner
and search for inbound references to a ticket's slug before retiring it.

## Narrative links, never restates

An index, README, overview, or neighbouring topic may summarize and link to
the owner, but carries no specification-grade detail: no ordered lists, exact
names, counts or field lists that can drift on their own. "Launch stacks
conduct before task material, ticket last; the order is in
`coga/prompt-composition`" is a summary; copying the layer list is a second
specification. Command semantics live with their owning capability. A command
ticket or recurring template owns its own behavior (`bootstrap/retire/ticket.md`
owns `coga retire`); rules several jobs share stay in a topic the ticket links.
`coga/cli` is an index, and installed `coga <cmd> --help` is the syntax authority.

**Sync rule.** A PR that changes an owner greps other surfaces for the fact
and fixes or deletes any restatement in the same PR. No test enforces this
across surfaces; the authoring rule is the enforcement and Dream's knowledge
scan is the backstop. A shipped definition has one committed owner, its
package copy; a repo copy of the same ref is a deliberate local override, a
separate artifact, not a second owner to keep in sync. `CLAUDE.md` /
`AGENTS.md` load in every agent session, so they carry pointers plus only the
rules needed outside `coga launch`, never an owning statement.

## Links do not load content

Composition includes attached refs only
([coga/prompt-composition](../prompt-composition/SKILL.md)). A markdown link
in a context or ticket is navigation: the agent reads the target only if
it chooses to open the file, subject to that repo’s access rules. So an
overview does not bring in its children. Knowledge a step requires must be
attached explicitly by ref or named as a required read in the task or its
step context;
a navigation link alone does neither.

## Attach or cite

Choose from the two audiences defined in
[context layout](../context-layout/SKILL.md#context-audiences): user topics
under `coga/` support operating Coga in adopting repos; the local
Coga-dev set supports developing Coga itself. Select by the task's need,
then apply the attach-or-cite test below. A shipped instruction must resolve
its required knowledge from the user set; a development link is optional
navigation, never a dependency.

For a job-owned contract or supporting file, name its persistent path and the
sections to read in the task's `## Context`. Do not recreate it as a context
just to put it in `contexts:`.

A ticket's `contexts:` is one ticket-wide list, composed whole into every
launch of every step; a workflow step's own `contexts:` composes only for
that step ([coga/workflows](../workflows/SKILL.md)). Decide per ticket across
all planned steps:

- **Attach** when a step must have the facts without being told to look:
  its correctness depends on rules spread across the topic, or the author
  cannot predict which facts it will hit. Test: would a launched step go
  wrong if this were absent from the prompt?
- **Cite** when steps need a few identifiable facts from a topic that is
  large relative to the rest of the prompt, or when the ticket will *edit*
  that topic (it gets read first anyway).

Measure relative size at authoring time with `approx_tokens` from
`coga launch --prompt-report` with a local trial `contexts:` edit; do not edit lifecycle frontmatter to measure,
and do not quote sizes (they go stale). No topic is
always-attach or always-cite.

A cite is one sentence in `## Context` naming the ref and path, saying it is
cited rather than attached, and naming the sections to read, followed by the
facts the step needs, cited as module plus symbol. Do not justify it by size.
The copied facts are a snapshot for that ticket, never a second owner. Citing
does not relax the sync rule: a ticket that changes behavior a cited topic
owns updates that topic and its dependent references in the same PR.

## Topic size review policy

Each topic is a directory holding `SKILL.md` with only `name` and a
one-sentence `description` stating its scope. Targets: 60 to 160 lines and
500 to 1,500 tokens (ceil(chars/4), frontmatter included); overview topics at
most 1,000 tokens. A topic over 200 lines, 10,000 bytes, or 2,500 tokens is
reviewed for a split into narrower leaves in its namespace, so tickets can
attach only the contract they need. An exception needs a recorded reason,
written in the oversized topic itself as one closing `Size exception:`
sentence saying why it stays whole. A reason kept only on a ticket
blackboard or in a PR leaves with them, and the next reader who measures the
topic cannot tell a decision from drift.
