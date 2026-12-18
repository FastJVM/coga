---
title: fix coga show
status: active
owner: nicktoper
created: 2026-11-23 23:11
workflow: null
---

## Description

`coga show <ticket>` is hard to read and leaves out what the owner wants to see.
Rewrite its report (`src/coga/resources/templates/coga/bootstrap/show/ticket.py`,
the command ticket's own `ticket.py`) so one call answers "where is this ticket,
what did it cost, and is it healthy".

### Problems today

- **Frontmatter is mangled.** The whole `ticket.md`, YAML header included, is
  passed through `rich.markdown.Markdown`. The header collapses into a paragraph
  (`title: … status: … owner: …` on one line), and nested workflow steps merge
  keys (`name: design contexts:`, `assignee: owner step: 3 (review-design)
  agent: claude`). Fields look missing because they are buried mid-line.
- **The raw event log is dumped.** Every `events.log` line is printed verbatim.
  Session records are multi-KB JSON objects (`[system] {"agent": …,
  "cache_read_input_tokens": …}`), so the useful history drowns in noise.
- **Token usage is missing.** Those same records carry input, output and cache
  tokens, model, elapsed time and turns, but show never totals them.
- **No health check.** Show does not say whether the ticket validates.

### Done when

- Frontmatter renders as a structured header: title, status, owner, operator
  (derived), agent, created, current step, and the frozen workflow's steps
  with assignee and gate, the current step marked. Every frontmatter field
  present in the file is shown; none is dropped or merged.
- Body and blackboard still render as Markdown, frontmatter excluded.
- The event log is summarised, not dumped: one short line per event (time,
  actor, what happened, step), with session records reduced to agent, model,
  step, exit kind and elapsed time.
- A usage section totals tokens (input, output, cache read/write) per step and
  per agent/model, plus overall, using the shared usage read API
  ([coga/usage](context:coga/usage)) rather than re-parsing JSON by hand.
- Ideally, a validation section lists `coga validate --task <ticket>` findings
  for this ticket, or says it is clean.
- Tests cover a live ticket with a frozen workflow and session records, a
  draft, and a `bootstrap/<name>` target. The `coga show` report docs are
  updated in the same PR.

## Context

Reproduce with `coga show v1/08-make-coga-s-built-in-commands-agent-agnostic`
(frontmatter mangling) and any ticket with session records, such as
`simplify/9-…` (raw JSON log). `coga/cli` points `show` at its report ticket.

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, draft cleanup, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal draft has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: draft                          # CLI state: draft, active, in_progress, paused, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    agent: codex                           # Optional configured main agent; activation supplies the default if absent.
    contexts:                              # Optional facts to include in every launch; attach only what is needed.
      - service/retries
    skills:                                # Optional ticket-wide procedures, in addition to workflow step skills.
      - infra/testing-conventions
    workflow: code/with-review             # Draft reference or null; live tickets have the frozen mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts, skills, and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow must be selected before activation. Creation with --workflow, or
activation of a draft reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      steps:
        - name: open-branch
          run: git/open-branch               # Local-first skill directory containing run.py.
          assignee: agent
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (open-branch)                    # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents activation while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

The recurring runner writes delegate on materialized period tickets. It
names the parent template's frozen bootstrap/<name> target.

BLACKBOARD (BELOW THE FENCE)
Keep current decisions and their reasons, verification, next actions, and
blockers here. Update current values in place instead of appending stale copies.

Optional ## Dev records branch:, base:, remote:, reviewed: (the commit OID),
and pr: (the full /pull/ URL). Write one field per line and omit unknown
values. coga/git owns the fields and the workflow that writes them.

Optional ## PR: one fenced YAML mapping of PR-preparation receipts (title,
author, head/base OIDs, review depth, files, review, checks). Record only actual
implementation and evidence, never placeholders; coga/pr-publication/
preparation owns the fields and the publishing workflow the review rules.

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.
