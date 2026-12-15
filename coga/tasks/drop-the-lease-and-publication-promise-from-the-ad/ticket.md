---
title: Drop the lease and publication promise from the address-pr-comments template
status: done
owner: nicktoper
created: 2026-11-30 09:56
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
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
agent: claude
---

## Description

Filed by Dream recurring/dream 2026-W49 (run 20261130T173331Z), Phase 2 knowledge scan shard ks-06, finding F42 (class stale).

The Description of src/coga/resources/templates/coga/recurring/address-pr-comments/ticket.md says that how a delegated period is preflighted, leased, published, timed out and left retryable is part of the delegate contract in coga/recurring/delegation. After the plain-Git migration (91c688048), that topic's ## Rules covers only preflight, the local period start, running the bootstrap agent, local completion on the done signal, and failure reporting that keeps the ticket. Recurring code has no period leases or publication. Reword the sentence to match the delegation topic.

Overlap: open PR https://github.com/FastJVM/coga/pull/1298 rewrites this template and keeps the sentence. Apply after #1298 lands, or raise it in that PR's review.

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
## Dev

pr: https://github.com/FastJVM/coga/pull/1313
branch: coga/drop-the-lease-and-publication-promise-from-the-
base: main
remote: origin
reviewed: 5ed8211f148e84c7aab80efbf5d2704150122a8b

## Notes

- PR #1298 merged 2026-12-01 and kept the stale sentence, so this applies on
  top of it. New wording mirrors the Rules of
  `coga/recurring/delegation` (preflight, local period start, done signal,
  failure keeps the ticket); "timed out" was also dropped because the topic
  states no timeout rule.
- `coga validate --json`: 80 issues, none mention address-pr-comments
  (pre-existing, unrelated to this one-paragraph edit).
- Peer review rebased onto `origin/main`. The new base added the implementation
  handoff state, and `git range-diff` confirmed the template patch was identical.

## PR

```yaml
title: Drop the lease and publication promise from the address-pr-comments template
author: claude
author_evidence: "The implementation ran in a Claude Code session (claude-opus-5-5)."
head: 5ed8211f148e84c7aab80efbf5d2704150122a8b
base: c523cc425f5ec50bbb7b3c40082bab775496a7d3
depth: deep
rationale: >-
  The change is a single template sentence. The Python 3.11 suite has one
  failure that reproduced on the base, and the Python 3.12 suite passed.
implementation: >-
  The Description points to the delegation rules for preflight, local start,
  completion on the done signal, and retaining the period after failure.
deviations: "None."
limitations: "Native Windows and macOS verification is deferred to release."
files:
  src/coga/resources/templates/coga/recurring/address-pr-comments/ticket.md: >-
    Align the Description with the delegation topic's Rules.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 5ed8211f148e84c7aab80efbf5d2704150122a8b
  base: c523cc425f5ec50bbb7b3c40082bab775496a7d3
  detail: >-
    Codex reviewed the full rebased diff against the delegation rules and
    runner paths for preflight, successful completion, and failure. The diff
    changes only the template description. No findings against the reviewed
    change. Codex did not participate in the Claude implementation session.
checks:
  - command: 'PYTHONPATH="$PWD/src" .venv/bin/python -m pytest -q'
    status: passed
    head: 5ed8211f148e84c7aab80efbf5d2704150122a8b
    base: c523cc425f5ec50bbb7b3c40082bab775496a7d3
    detail: "Linux (Pop!_OS 24.04 LTS), Python 3.12.12. 3303 passed, 29 skipped in 328.90s."
  - command: 'PYTHONPATH="$PWD/src" "$UV_PROJECT_ENVIRONMENT/bin/python" -m pytest -q'
    status: failed
    head: 5ed8211f148e84c7aab80efbf5d2704150122a8b
    base: c523cc425f5ec50bbb7b3c40082bab775496a7d3
    detail: >-
      Linux (Pop!_OS 24.04 LTS), Python 3.11.15, using a temporary environment
      from uv sync --locked --python 3.11 --extra test. 3302 passed, 29 skipped,
      1 failed in 364.82s. The same command scoped to
      tests/test_config.py::test_layout_context_artifact_symlink_rejected
      reproduced the failure on the base snapshot (1 failed in 0.51s).
  - command: coga validate --task drop-the-lease-and-publication-promise-from-the-ad --json
    status: passed
    head: 5ed8211f148e84c7aab80efbf5d2704150122a8b
    base: c523cc425f5ec50bbb7b3c40082bab775496a7d3
    detail: "One valid ticket, zero issues."
  - command: git diff --check origin/main HEAD
    status: passed
    head: 5ed8211f148e84c7aab80efbf5d2704150122a8b
    base: c523cc425f5ec50bbb7b3c40082bab775496a7d3
    detail: "No whitespace errors in the committed diff."
```

