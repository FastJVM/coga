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
step: 4 (review)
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

pr: https://github.com/FastJVM/coga/pull/1381
branch: coga/keep-coga-source-repo-paths-out-of-shipped-prose
base: main
remote: origin
reviewed: 615155c4e43dea24f279fa34290fcafe48a196e2

## Implementation notes

- Rule added as one paragraph at the end of coga/context-layout "## Context audiences"; no other surface restates it (per coga/knowledge).
- Optional packaging test added: `test_shipped_prose_never_cites_coga_source_only_names` in `tests/test_packaging.py`, with a deliberately small denylist `COGA_SOURCE_ONLY_NAMES` (the three names from PRs #1297/#1315). Extend it when a Dream scan finds a new source-only name.

## Peer review

- Rebased with the ticket-enter script and merged the already published implementation tip. The merge left the rebased tree unchanged and allows a fast-forward push.
- Replayed the three affected resources from before and after 8bf060e32 and a59704d1a in temporary package trees. The guard rejected all three originals and accepted all three corrections.
- Repository validation exited 1 with five errors on `idle-repo-issue` and 57 warnings. Running the base package against the same checkout produced identical issues. This ticket validates cleanly.

## PR

```yaml
title: "Keep Coga-source-only paths out of shipped prose"
author: claude
author_evidence: "Claude recorded COGA_EXPECTED_AGENT=claude in the implementation handoff."
head: 615155c4e43dea24f279fa34290fcafe48a196e2
base: b2fc42629121a0b22c0c9b45ecf51e3aef97227f
depth: deep
rationale: >-
  Repository validation failed on an unrelated ticket, which requires deep review under the publication rubric.
  The base package reports identical issues. The scoped check, historical examples and full Linux suite
  support approval of this documentation and test change.
implementation: >-
  Adds the authoring rule to Context audiences and checks packaged resources for the three known names
  from the bootstrap import and Dream scan regressions.
deviations: "None. The optional packaging check is included."
limitations: >-
  The test matches literal substrings, including in Python comments. It can flag incidental mentions
  and misses unlisted names. Native Windows and macOS checks are deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md: "Owns guidance for authors of shipped prose."
  tests/test_packaging.py: "Checks packaged templates and top-level Markdown for the known names."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 615155c4e43dea24f279fa34290fcafe48a196e2
  base: b2fc42629121a0b22c0c9b45ecf51e3aef97227f
  detail: >-
    Codex independently reviewed the full two-file diff against origin/main with no overlap with Claude's
    implementation session. Verified the single owner, resource discovery and failure reporting.
    Replayed all three affected files before and after 8bf060e32 and a59704d1a in temporary package trees.
    The guard rejected the originals and accepted the fixes. No runtime or data format changes.
    No unresolved findings.
checks:
  - command: 'PYTHONPATH=$PWD/src "$TMPDIR/review/bin/python" -m pytest -q -n auto'
    status: passed
    head: 615155c4e43dea24f279fa34290fcafe48a196e2
    base: b2fc42629121a0b22c0c9b45ecf51e3aef97227f
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.11.15, 3185 passed, 27 skipped, 0 failed in 63.97s. Used a temporary environment with the test extra and pytest-xdist."
  - command: 'PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q tests/test_packaging.py'
    status: passed
    head: 615155c4e43dea24f279fa34290fcafe48a196e2
    base: b2fc42629121a0b22c0c9b45ecf51e3aef97227f
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.12.12, 42 passed, 0 skipped, 0 failed in 13.92s."
  - command: '.venv/bin/coga validate --task "$COGA_TASK_SLUG" --json'
    status: passed
    head: 615155c4e43dea24f279fa34290fcafe48a196e2
    base: b2fc42629121a0b22c0c9b45ecf51e3aef97227f
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.12.12, 1 ticket validated with no issues in 0.33s."
  - command: '.venv/bin/coga validate --json'
    status: failed
    head: 615155c4e43dea24f279fa34290fcafe48a196e2
    base: b2fc42629121a0b22c0c9b45ecf51e3aef97227f
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.12.12, exit 1 in 1.37s. All five errors concern obsolete skills
      fields and missing instructions on idle-repo-issue. All 57 warnings and five errors matched the
      base package on the same checkout (PYTHONPATH="$TMPDIR/review-base/src" .venv/bin/python -m coga.cli validate --json,
      exit 1 in 1.55s).
  - command: "git diff --check origin/main...HEAD"
    status: passed
    head: 615155c4e43dea24f279fa34290fcafe48a196e2
    base: b2fc42629121a0b22c0c9b45ecf51e3aef97227f
    detail: "No whitespace errors."
```
