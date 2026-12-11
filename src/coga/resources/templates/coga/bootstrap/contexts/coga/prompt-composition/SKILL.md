---
name: coga/prompt-composition
description: How `coga launch` builds an agent prompt — the exact layer order, how the one session-conduct resource is selected, what each layer reads (packaged fixed text, never a repo override), the three-region ticket extract, the blocker preamble and authoring projection, failure on missing refs, what never composes, `--prompt-report`, and that the current assembler is retained.
---

# Prompt composition

When an agent phase remains after any `ticket.py` phase
([coga/script-tickets](../script-tickets/SKILL.md)), launch builds one prompt.
The prompt is a pure function of the files on disk at that moment: nothing
carries over from an earlier session, so a corrected file takes full effect
on the next launch. There is no follow-up loading.

## Layer order

1. **Header**: task ref, title, exact task directory, status.
2. **Base prompt** (resource `prompt.md`): the rules every session needs —
   ticket-file editing rules, boundaries, the [Git conventions](../git/SKILL.md),
   and where to put durable state and disposable scratch.
   [Run state](../launch/SKILL.md#run-state)
   **Ticket loop** (resource `prompt-ticket.md`) follows it for a task ticket
   only: the blackboard, `bump`, and `block` loop. A stateless
   `bootstrap/<name>` target omits it, since it has no lifecycle; its own
   ticket says how it finishes.
3. **Session conduct**: exactly one resource chosen by launch context
   ([below](#session-conduct)).
4. **Blocker preamble** (`prompt-blocker-resolution.md`), only when the
   filtered blackboard has open `## Blockers` asks; see below.
5. **Repo context**: `<coga root>/context.md`, if present.
6. **Ticket contexts**: each `contexts:` ref, in list order.
7. **Step**: each of the current step's `contexts:` refs, in list order, as
   a layer titled `Current step: <step> — <ref>`; or, for a step with no
   `contexts:`, its inline section from the live workflow definition
   ([coga/workflows](../workflows/SKILL.md)).
8. **The ticket**, contiguous in on-disk order: `## Description`, then
   `## Context`, then the live blackboard.
After the task layers, launch appends a `## Launch arguments` JSON block only
when positional launch arguments were given ([coga/launch](../launch/SKILL.md)).
The last line of every spawned prompt is a unique `coga-launch: <uuid>`
marker; it is not a layer and the report never shows it.

## Session conduct

How a session executes is a property of the **invocation**, not of the task.
Exactly one conduct resource sits immediately after the base prompt (and
the ticket loop, when composed); it is selected, never stacked or appended
after task layers, and both those layers defer to it for every instruction
to ask or to block. What each posture
requires is the resource text itself.

| Launch context | Resource | Chosen by |
| --- | --- | --- |
| `attended` | `prompt-attended.md` | ordinary `coga launch` (including a human-typed direct period-task launch), `coga chat`, guided `coga ticket`, any recurring spelling with `--interactive`; also the default |
| `megalaunch` | `prompt-megalaunch.md` | `coga megalaunch` |
| `recurring` | `prompt-queue.md` | runner-owned recurring runs: bare sweep, `--force`, `coga run recurring-scan`, `recurring launch <name>`, a period task's agent phase, a delegated stateless bootstrap session |

It is never ticket frontmatter, config, or a user flag on an ordinary launch.
An unknown context or missing resource refuses the launch like any missing
layer. The blocker preamble and `## Launch arguments` are task state and invocation
input, not conduct, and never change which resource is selected.

## What each layer reads

- The fixed text layers (`prompt.md`, `prompt-ticket.md`, the three conduct
  resources and `prompt-blocker-resolution.md`) are kernel source read from
  the installed package, as are three templates other commands render:
  `blackboard.md` (the stock placeholder `coga create` writes;
  [coga/blackboard](../blackboard/SKILL.md)), `ticket.md` (the ordinary
  `coga create` body; one literal `{description}` is replaced) and
  `retire.md` (the `coga retire` task body). Changing one is a source edit to
  Coga, not a repo customization: there is no repo override. `coga validate`
  reports a leftover `<coga root>/resources/` entry as an error
  (`retired-resource-overrides`) because it no longer changes anything; put
  repo-specific wording in `context.md` or a context.
- Contexts, ticket and step alike, resolve local-first, then the package
  bootstrap copy ([coga/context-layout](../context-layout/SKILL.md)).
- Each document layer (`context.md`, every ticket context and step context)
  begins with one line `Source: <path>`: the file's path relative to the
  checkout root when it is inside the checkout, else absolute (a packaged
  copy). It lets the agent resolve the document's relative links. Resources,
  an inline workflow section and the ticket regions carry no `Source:` line.
- Every layer except the generated header is
  **normalized** before it composes: a leading YAML frontmatter block of a
  whole file (resource, `context.md`, context) and whole-line HTML
  comment blocks are dropped; a resource's or context's leading
  document title is dropped when it is the body's one shallowest heading,
  since the `##` layer heading names the layer; and the remaining ATX
  headings are demoted so the shallowest sits at `###`. Only one `#`
  heading (the task header) and one `##` per layer remain. Lines inside code
  fences are never touched, an unterminated `<!--` stays as text, inline
  comments within a prose line stay, and setext headings are not rewritten.
  The session-conduct layer takes its heading from the resource's leading
  heading, so it names the selected context (`## Session conduct —
  attended`), falling back to `Session conduct`.
- Markdown links inside a context are not followed; only attached
  refs compose ([coga/knowledge](../knowledge/SKILL.md)).
- A missing context or packaged resource refuses the launch, naming
  the paths checked, before it writes the ticket or spawns. A deleted
  workflow definition composes a placeholder and is reported by
  `coga validate` instead; an existing but malformed or unreadable one
  refuses.

## The ticket is a three-region extract

Composition first drops complete HTML comment blocks from the body above
the fence, so a comment holding `##` lines (such as the ticket guide) neither
ends nor starts a section; the file and every other parser are unchanged. It
then takes each `##` section (heading case-insensitive, fence-aware,
so a `##` line inside a code fence does not end it) and carries only
`## Description`, `## Context`, and the blackboard region. Every other `##`
section above the fence is uncomposed: it reaches no layer, but launch and
`--prompt-report` print an `uncomposed-section` warning naming it, as
`coga validate` does. Where that material belongs is owned by
[coga/tickets](../tickets/SKILL.md) (Body regions). The exact
`## Superseded designs` content is replaced by a short pointer to the ticket
file and archive heading; the stored ticket is unchanged. The stock
blackboard placeholder (packaged `blackboard.md`) is dropped wherever it stands as a
block of whole lines outside a fence, before the archive pointer is added. A
blackboard region left empty composes as `*No state recorded yet.*`.

## Blocker preamble versus authoring

The preamble is derived from state, not a flag: it appears while unresolved
asks exist and disappears once `coga unblock` records an answer, so it
survives a session that dies mid-discussion. It lists open asks verbatim and
makes resolve-or-re-block the session's first job. Open asks compose once:
while the preamble lists them, the blackboard layer replaces exactly those
entries with one pointer line and keeps resolved entries with their
`resolved:` lines. An unchecked entry followed by a `resolved:` line counts
as resolved, as in the blocker parser.

Guided `coga ticket` authoring composes an ephemeral projection: the
context `coga/tickets/authoring/interview` is appended to `contexts:`,
`step:` is removed so no step layer composes, and the blocker preamble is
off. Blocker text, open asks included,
still appears in the blackboard layer, so authoring a blocked ticket neither runs its step,
resolves its asks, nor unblocks it. The stored ticket keeps its workflow
position. Authoring composes through the same normalization, so the ticket
guide comment is absent from its prompt; the interview context directs the agent
to read the guide in the ticket file, which it must read to edit anyway.

## What never composes

- Event logs (a ticket's `events.log`, `coga/log/`, `coga/log.md`): never a layer; [retention](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/trim-log/ticket.md) bounds eligible old history in `coga/log.md`. Only the blackboard carries state forward.
- Ticket attachments and superseded-design text (pointer only).
- HTML comment blocks and file frontmatter, from any layer.
- The stock blackboard placeholder.
- Unattached contexts, docs pages, and anything reached by a link.

## Measuring

`coga launch <ref> --prompt-report` prints one line per layer (layer id, ref,
bytes, `approx_tokens` = ceil(chars/4)) and the total, all measured on the
normalized text, a document layer's `Source:` line included; the `session_conduct`
line names the selected resource, the ticket's regions stay separate lines so
an oversized blackboard is visible. It works on unlaunchable stubs. A prompt too large for
one argv argument is delivered as a pointer to the prompt file;
such a size usually means context bloat.

The flag stays with launch because it reports the launch-selected composition and
provenance, rather than an independent ticket report.

## Assembler ruling

The current assembler is retained.

Implementation detail (prompt files, the launch marker's cache rationale,
error classes, argv delivery) is in
[coga-dev/internals/compose](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/compose/SKILL.md).
