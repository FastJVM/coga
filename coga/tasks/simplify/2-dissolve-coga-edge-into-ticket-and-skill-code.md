---
title: Dissolve coga_edge into ticket- and skill-owned code
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga-dev/microkernel
- coga-dev/codebase
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
  - name: review-design
    skills: []
    assignee: owner
  - name: implement
    skills:
    - code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    skills:
    - code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    skills: []
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    skills:
    - code/address-pr-comments
    assignee: owner
step: 1 (design)
agent: claude
---

## Description

Remove src/coga_edge/. Every edge implementation moves beside its single owner (a packaged ticket or skill, shipped in the wheel under resources/templates/) or, if it is genuinely shared infrastructure, into the microkernel. Recurring tickets gain a bundled fallback so wheel upgrades still deliver their logic.

## Context

### Placement rule (replaces the coga_edge rule)

Code lives beside its owner: a packaged ticket (`ticket.py` or attachments)
or a packaged skill (`run.py` plus helpers). Only genuinely shared
infrastructure or a reviewed co-versioned command contract goes in
`src/coga/` (microkernel). `src/coga_edge/` is removed. Everything ships in
the wheel under `src/coga/resources/templates/`.

### Module placement

- Tickets (single consumer):
  - `authoring` -> `bootstrap/ticket`
  - `megalaunch` -> `bootstrap/megalaunch`
  - `slack` -> `bootstrap/slack`
  - `phone_home`, `trim_log`, `blocker_reminders`, `blackboard_size` -> their recurring tickets
  - `validate_drift`, `cleanup_orphan_markers` -> the Dream ticket's attachments (replace `python -m coga_edge.<worker>`)
  - `migrate_step_scripts`, `migrate_in_progress` -> bootstrap command tickets, or delete if no frozen ticket still needs them (verify first)
- Skill-owned: `ticket_git`, `git_workflow` become a skill-side library
  under the `git/` skills (e.g. `skills/git/_lib/`), loaded by sibling
  `git/*` `run.py`. Resolve `code/merge-pr`'s cross-namespace import (move
  under `git/` or another route). `migrate_step_scripts` currently imports
  `ticket_git` and `validate_drift` imports `migrate_step_scripts`; untangle.

### Constraints / decisions already made

- Keep `enter:`/`exit:` step scripts per workflow. No repo-wide default hook;
  Git policy stays swappable by choosing skills, not kernel logic.
- Recurring tickets must resolve from the bundled package unless the repo has
  a local fork, so wheel upgrades still deliver logic once shims go away.
  Define what counts as a fork and how existing shim copies migrate.
- Core still never imports ticket/skill implementations.
- Update docs that own the old rule: `AGENTS.md`, `coga-dev/microkernel`,
  `coga-dev/codebase` (+ gotchas), `coga/edge-code` (+ upgrades), release
  notes, packaging (`pyproject.toml` packages), and tests
  (`test_edge_distribution`, `test_packaging`, `test_recurring_shims`, ...).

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
    status: draft                          # CLI state: draft, active, paused, blocked, done, canceled.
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
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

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

## Origin

Decided with the owner in a `coga chat` session (2026-12-04):
- Direction: no `coga_edge`; code is a ticket's/skill's, else microkernel.
- Considered and rejected: moving `ticket_git` into core (would make Git
  policy kernel); a repo-wide default enter/exit hook (owner prefers
  per-workflow hooks).
- Open for design: bundled-fallback mechanics for recurring tickets; skill
  library loading mechanism; fate of the migration modules.
