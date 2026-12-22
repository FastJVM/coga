---
name: coga/blackboard
description: The writer's contract for a ticket blackboard — locating the fence, scoping edits, live sections and superseded designs, the stale-note cleanup pass, size limits, the size report and their remedy, and safe concurrent writes. Attach to tickets whose work writes blackboards programmatically.
---

# Writing to a ticket blackboard

The blackboard is everything below the `<!-- coga:blackboard -->` fence in a
ticket: working memory shared by human and agent and carried between
stateless sessions. Its live state is composed into every launch
([coga/prompt-composition](../prompt-composition/SKILL.md)); the event logs
([coga/git](../git/SKILL.md#logs)), written only by CLI commands, hold
lifecycle history and are never composed.
Working state the next run must read goes here and stays small; history goes
in the log.

## The fence

The fence counts only as a whole line: no leading indentation, optional
trailing whitespace. Markdown is not parsed, so an own-line fence inside a
code block counts, while an inline mention does not.

- **Never locate the fence by substring** (`split`, `find`, `partition`,
  unanchored `grep`/`sed`): a quoted fence in prose truncates the body.
- **Exactly one fence.** Readers fail on zero or several. Bootstrap command
  tickets legitimately have none.
- **Scope each edit.** Compute every transform on the blackboard region, never
  on whole-file text, so a `## Heading` pattern cannot hit the body, and never
  reformat the YAML while writing below the fence.

What may be edited above the fence is owned by
[coga/tickets](../tickets/SKILL.md) (agents: `contexts` and body sections).

## Section regimes

Match the section's regime; do not invent a fourth.

- **Live state: rewrite in place.** One current value per named line. `## Dev`
  holds the ticket Git record (`branch:`, `base:`, `remote:`, `reviewed:`,
  `pr:`); [coga/git](../git/SKILL.md#ticket-git-record) owns its fields and
  which step writes each. Old values live in git. `## Blocker checks` holds
  one `- <ask-key> last_checked: <stamp>` line per ask that the
  [`blocker-checks` job](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-checks/ticket.md) found unmet; its helper updates the stamp in
  place.
- **Record: append, never delete.** `## Superseded designs` takes dated
  entries (shape [below](#superseded-designs);
  only an archive pointer composes). `## Blockers` takes one checkbox per ask,
  `- [ ] [YYYY-MM-DD HH:MM] [actor] id=<id> reason`;
  `coga unblock` marks it `- [x]` and appends `resolved:`. Only checkbox
  records are asks. The removed plain-line format,
  `- [YYYY-MM-DD HH:MM] [actor] reason`, is now ordinary text, so
  `coga unblock` finds no open ask in it. In an adopting repo, rewrite such a
  line by hand as `- [ ] [ts] [actor] id=<id> reason` with a unique id (for
  example the timestamp as `YYYYMMDDTHHMM00`). For an answered one, write
  `- [x]` and keep its `resolved:` line directly below. Blocker readers
  ignore fenced examples and superseded sections.
  A `resolved:` line answers the nearest checkbox ask above it, whatever text
  lies between them. One left under an unconverted plain line therefore marks
  the open checkbox ask above that line as answered, so `coga unblock`, the
  blocker preamble and the reminders no longer see it (known limitation, no
  follow-up ticket). Convert the plain line, or delete it with its
  `resolved:` line.
  The writer does not (known limitation, unfixed): when a real ask is open,
  `coga unblock` (the `bootstrap/unblock` ticket's `ticket.py`, which calls
  `blackboard.resolve_open_blockers_text`) also flips `- [ ]`
  examples in fences and superseded sections and appends `resolved:` to
  them, so keep example blockers out of a blackboard that may be unblocked.
- **Authoring scratch: synthesize before launch.** `## Evaluator review`,
  `## Ticket authoring notes`, `## Proposals`. The `bootstrap/ticket` cleanup
  folds durable substance into the body; for a ticket that has never launched
  it keeps `## Superseded designs` and resets the rest to the stock
  placeholder; otherwise it removes only the authoring sections it used.
  Launch does not check for leftover scratch: it composes whatever the
  blackboard holds.

## Superseded designs

When a design changes, rewrite `## Description` and `## Context` to describe
current work, with live requirements under `###` subheadings. Other top-level
body sections do not compose. Move the abandoned plan below the blackboard
fence into one `## Superseded designs` section; append dated entries oldest
to newest:

```markdown
## Superseded designs

### YYYY-MM-DD — <abandoned direction>

Superseded by: <current direction or decision>
Reason: <why the ticket pivoted>

<prior plan, acceptance details, and evidence worth retaining>
```

Retain enough to understand or reconsider the old plan, with copied headings
at `####` or deeper inside each entry. Keep history in this single section,
not scattered under alternative headings or left only in Git; only the exact,
unindented `## Superseded designs` heading starts it. The body may carry one
short pointer when a reviewer needs it; keep current decisions and their
rationale in live notes. The prompt includes only a pointer to the stored
history.

An `## Evaluator review` written by a live workflow step is working state
for the next owner gate, not authoring residue.

## Stale-note cleanup

Keeping the blackboard useful is part of reading it. Each time an agent loads
or resumes a ticket, it deletes notes that clearly no longer help the work, as
the ticket-loop prompt layer instructs. This is a light pass during ordinary
ticket work. It needs no separate review step, ticket, or approval.

- **Delete directly:** finished scratch, status lines a later value replaced,
  plans the work moved past and whose rationale nothing still relies on,
  dead ends already ruled out, and step-local notes a completed step no longer
  needs. Git keeps the old text.
- **Keep:** current decisions and their reasons, active blockers, the
  worklist, and verification evidence the handoff still needs.
- **Never delete:** any section a Coga command or runner wrote (the
  CLI-maintained `## Dev`, `## Blockers`, `## Blocker reminders`,
  `## Blocker checks` and `## Step exit failure`, a
  runner's `## Recipe Failure`), the `## PR` preparation record, the
  `## Superseded designs` record, an `## Evaluator review` a live step or
  gate still reads, or a recurring carrier's cross-run
  state. A design that changes moves into
  `## Superseded designs` [as below](#superseded-designs); it is not deleted.

Age only prompts the check; an old note that still carries a live decision
stays. When unsure whether a note still helps, keep it. The pass trims live
notes only; moving dated evidence that still matters out of an oversized
blackboard is the [size remedy](#size-and-its-remedy).

## Size and its remedy

`coga validate` (`large-blackboard`) and launch warn above 32 KiB of live
notes. The bundled `blackboard-size` recurring job, when selected in
`recurring/jobs.toml` ([selection](../recurring/templates/SKILL.md#selection-and-state)),
reports the same findings weekly: each flagged ticket's ref, measured size and the threshold. Its alert
is informational. It creates no ticket, review or block, and an exceptional
large blackboard may stay as it is. When `coga launch --prompt-report` shows the blackboard as the
largest layer, do not delete history. Move dated evidence into sibling attachments (`tasks/<slug>/<topic>.md`,
opening with an HTML comment naming the task and move date), and leave the
current handoff, worklist and verification with a pointer to each. Keep
`## Dev` and `## Blockers` in place, since CLI readers do not follow links.
Material several tickets cite belongs in an unattached context. Record the
before/after layer sizes on the blackboard. A moved section leaves a
same-named heading holding only the pointer, so references to it (an
evaluator review citing `## Design`) still resolve.

The remedy is for live tickets. A flagged `done` or `canceled` ticket is not
trimmed: one with no live recorded checkout is left to Dream's retro pass, and
one with a live checkout is retirement debt that a later Dream run retires once
the checkout is gone, or `coga retire <slug>` retires sooner ([Dream template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/dream/ticket.md) owns that split). A section a writer rewrites
every run (a recurring template's state, Dream's own per-run report) is not
trimmed by hand either: the next run overwrites the edit, and
[coga/period-task](../period-task/SKILL.md) says to touch only your own keys.
Route it to its owner as a decision (attachment, exemption, or accepted
warning).

## Sharing cleanup

Edit the local ticket. Follow [coga/git](../git/SKILL.md) to share it.

## What later passes do to content

- A replaced live value leaves the section; git keeps it.
- A replaced design moves into the single `## Superseded designs` section;
  the body keeps at most a one-line pointer. Keep rationale still needed for
  current work in live notes.
- A resolved blocker keeps its ask.
- A recurring run's blackboard is deleted when the run finishes: last-run
  state goes on the parent template's blackboard and anything durable into a
  doc before closing ([coga/period-task](../period-task/SKILL.md)).

## Concurrent writers

The ticket owner coordinates writes. A script can use
`blackboard.update_blackboard` for a local read and atomic replacement.
Concurrent writers can overwrite one another. Keep edits scoped to the
sections the current step owns.
