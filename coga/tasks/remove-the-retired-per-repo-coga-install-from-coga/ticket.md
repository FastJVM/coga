---
title: Remove the retired per-repo Coga install from .coga and account for everything
  Coga writes
status: active
owner: nicktoper
created: 2026-12-04 11:00
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
  - name: review-design
    assignee: owner
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    contexts:
    - coga/steps/code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
step: 1 (design)
agent: claude
---

## Description

Found in magicator on 2026-12-04: coga/.coga still held a full per-repo Coga install from 2026-07-14 (src/, a 171 MB .venv/, bin/coga, COGA_PIN pinned to 1bf1ce3a, pyproject.toml, README.md, requirements.txt) next to the live state (megalaunch-selection.json, recurring-runs/, dream-scans/). Nothing used it: the coga on PATH is the uv tool. No current Coga version detects it: src/coga has no reference to COGA_PIN, and run_state.legacy_state only inventories .coga/data and .coga/tmp, so coga validate reported 242 bytes of legacy state and missed 173 MB. The owner deleted it by hand.

### 1. Remove the retired install

- Detect every file and directory an earlier Coga version placed in the `.coga/` state directory
  (at least `src/`, `.venv/`, `bin/`, `COGA_PIN`, `pyproject.toml`, `README.md`,
  `requirements.txt`, `data/`, `tmp/`), and report it in `coga validate` with its size.
- Remove it with `coga validate --fix` (or the existing legacy-state cleanup path), never touching
  live state: the megalaunch selection, `recurring-runs/`, `recurring-clone/`, `dream-scans/`,
  run records. Keep the existing rule for pending handoff markers.
- Test with a fixture holding both a retired install and live state.

### 2. Principle: Coga accounts for everything it writes (owner wording)

Propose to the owner a principle for `coga-dev/principles`, next to "Coga is stateless": every
path Coga writes, in the repo or in its state directory, has a declared owner (a module and a
version range) and a removal path. When a version stops writing a path, the same change teaches
`validate` to detect it and `--fix` to remove it, so no upgrade leaves files behind silently.
The owner decides the wording; record the decision on the blackboard.

### 3. Consequence: one inventory

Write the inventory of everything Coga writes today (tracked files under the Coga root,
machine-local state under `.coga/`, the gitignored files `coga init` adds) in one place that
`validate` reads, rather than another hand-kept list. Check it against
`coga-dev/packaging` and the `tests/test_packaging.py` exceptions.

### Exit

- In a repo carrying the July 2026 install, `coga validate` reports it and `--fix` removes it.
- Live state survives.
- The principle is in `coga-dev/principles` in the owner's wording.

## Context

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

The blackboard is a notepad to be written to often as the human and agent works through a task.
