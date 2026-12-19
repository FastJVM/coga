---
title: Keep Coga-source-repo paths out of shipped prose
status: active
owner: nicktoper
created: 2026-12-07 13:29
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
step: 2 (peer-review)
agent: claude
---

## Description

Filed by Dream run recurring/dream, period 2026-W50, Phase 2 knowledge scan (shard ks-16), class gap. Two done tickets fixed the same defect class one file at a time, each found by a Dream scan after it shipped: stop-the-shipped-bootstrap-import-skill-presenting (PR #1297) and stop-shipped-dream-scan-skills-presenting-coga-rep (PR #1315). In both, shipped skills presented the Coga source repo's own paths and installed skills (coga/skills/clarity, google-agents-cli-* packs, marketing/write-post) as if they were the reader's repo. The second ticket's decision was "shipped skills should not carry source-repo anecdotes". No context states that authoring rule. The owning section is coga/context-layout "## Context audiences" (src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md:35-51). Proposed: add one sentence there, and per coga/knowledge nowhere else. Shipped prose (packaged contexts, skills, workflows, recurring templates) must not cite paths, skills or packs that exist only in the Coga source checkout as facts about the reader's repo. Use generic examples, and keep Coga-repo-specific notes in a coga-dev/ topic. Optionally add a packaging test that greps shipped resources for known source-only paths.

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
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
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

The recurring runner writes delegate on recurring run tickets. It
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

## Dev

branch: coga/keep-coga-source-repo-paths-out-of-shipped-prose
base: main
remote: origin

## Implementation notes

- Rule added as one paragraph at the end of coga/context-layout "## Context audiences"; no other surface restates it (per coga/knowledge).
- Optional packaging test added: `test_shipped_prose_never_cites_coga_source_only_names` in `tests/test_packaging.py`, with a deliberately small denylist `COGA_SOURCE_ONLY_NAMES` (the three names from PRs #1297/#1315). Extend it when a Dream scan finds a new source-only name.
- `coga validate --json` errors are pre-existing and only on unrelated task `idle-repo-issue`.

## PR

```yaml
title: Keep Coga-source-only paths out of shipped prose
author: claude
author_evidence: Implement session ran under Claude (COGA_EXPECTED_AGENT=claude).
head: 3ff7775673a3f8837b7d4be8c8d85de15178598b
base: c1e88a5a7a633d9c257a743310bccc34b0253a1b
depth: skim
rationale: One authoring-rule paragraph plus a denylist packaging test; no runtime behavior changes.
implementation: States in coga/context-layout Context audiences that shipped prose must not cite Coga-source-only paths, contexts, skills or packs as the reader's, and adds a packaging test that rejects the known source-only names in shipped resources.
deviations: None.
limitations: The test only catches the listed names, not new source-only references. Native Windows and macOS verification is deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md: Owning statement of the shipped-prose authoring rule.
  tests/test_packaging.py: Denylist test over shipped resources for known Coga-source-only names.
review:
  reviewer: other-agent
  kind: independent
  status: pending
  detail: Peer-review step follows.
checks:
  - command: .venv/bin/python -m pytest -q tests/test_packaging.py
    status: passed
    head: 3ff7775673a3f8837b7d4be8c8d85de15178598b
    base: c1e88a5a7a633d9c257a743310bccc34b0253a1b
    detail: 42 passed.
  - command: .venv/bin/python -m pytest -q -x -n auto
    status: passed
    head: 3ff7775673a3f8837b7d4be8c8d85de15178598b
    base: c1e88a5a7a633d9c257a743310bccc34b0253a1b
    detail: 3185 passed, 27 skipped on Linux.
  - command: .venv/bin/coga validate --json
    status: passed
    head: 3ff7775673a3f8837b7d4be8c8d85de15178598b
    base: c1e88a5a7a633d9c257a743310bccc34b0253a1b
    detail: No new issues; existing errors only on unrelated task idle-repo-issue.
```
