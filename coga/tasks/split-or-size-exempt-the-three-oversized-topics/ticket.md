---
title: Split or size-exempt the three oversized topics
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

Filed by Dream run recurring/dream, period 2026-W50, Phase 3 contract audit (shard ca-02), class drift. coga/knowledge "Topic size review policy" (src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md:126-132) says a topic over 200 lines, 10,000 bytes, or 2,500 tokens is reviewed for a split, and keeping it whole needs one closing `Size exception:` sentence. Three topics exceed the threshold with no such sentence:
- docs/contexts/coga-dev/testing/SKILL.md (358 lines, 23,040 bytes). "Known suite failures" and "Verification tiers and receipts" are natural leaves.
- src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md (222 lines, 12,176 bytes; open PR #1339 edits it).
- src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md (10,108 bytes, 108 over; PR #1339 edits it).
coga-dev/microkernel and coga-dev/internals/agent-spawn show the expected `Size exception:` form. Decide per topic whether to split it into narrower leaves or append a `Size exception:` sentence that states why it stays whole. That choice is the owner's, which is why Dream filed a draft instead of a PR. Land the git and configuration changes after #1339.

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

## Dev

branch: coga/split-or-size-exempt-the-three-oversized-topics
base: main
remote: origin

## Decisions

- 2026-12-19, owner (attended): split both remaining oversized topics.
  - coga-dev/testing: move Known suite failures, Verification tiers and
    receipts, Reviewer test environment into child leaves.
  - coga/git: core keeps checkout policy, Git record, branch to merge, logs;
    new leaves git/step-scripts (branch scripts, coga sync, recurring
    scripts), git/session-publish, git/format-migration.
- coga/configuration needs nothing: #1339 merged 2026-12-09 and the topic is
  now 9,676 bytes / ~2,420 tokens / 174 lines, under every threshold.
- Owner approved one more testing leaf (environment) so the parent fell under
  threshold, and adding coga/git/session-publish to the two active
  session-publish tickets that attached coga/git.

## Handoff

Implementation committed at the `## PR` head; rebased on origin/main (no-op).
Peer review: check leaf boundaries, the parent child maps, and that each
moved section is verbatim apart from link depth and cross-reference wording.

## PR

```yaml
title: Split the oversized coga-dev/testing and coga/git topics into leaves
author: claude
author_evidence: "Attended implement session run by Claude Opus 5.5 (coga launch 22fd8a3c)."
head: df7cbd2afd144903fa65d2a76044614233148e0f
base: 8946b75e3efcebee77931593100535f451847197
depth: skim
rationale: >-
  Documentation restructure with no behavior change: sections move verbatim
  into leaves, with only link depth and cross-reference wording adjusted.
  Code files change only in comments and docstrings. Skim the leaf boundaries
  and the parent child maps; the full suite and a link check cover the rest.
implementation: >-
  coga-dev/testing moves its environment, verification, known-failures and
  reviewer-environment sections into child topics (parent 362 to 145 lines).
  coga/git keeps checkout policy, Git record, branch to merge and logs and
  moves step-scripts (with coga sync and recurring scripts), session-publish
  and format-migration into packaged child topics (434 to 129 lines). Every
  leaf is under 200 lines, 10,000 bytes and 2,500 tokens. Inbound anchors,
  context: links, contract pointers and packaging registries follow.
deviations: >-
  Owner chose splits over size exceptions for both topics, plus one extra
  testing leaf (environment) so the parent fell under threshold.
  coga/configuration needed no change: after #1339 it is 9,678 bytes, 174
  lines, about 2,420 tokens.
limitations: >-
  reviewer-environment is a 13-line leaf, below the 60-line target, kept as
  the owner chose. Two active tickets
  (session-publish-refuses-a-carried-ticket-on-its-ow,
  session-publish-refuses-mergeable-state-on-a-stale) attach coga/git and
  now get only the core; the owner approved adding coga/git/session-publish
  to their contexts (done in the working tree, published with ticket state).
files:
  AGENTS.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/README.md: "Index the new leaves."
  docs/contexts/coga-dev/codebase/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/contexts/coga-dev/microkernel/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/contexts/coga-dev/releasing/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/contexts/coga-dev/testing/SKILL.md: "Parent keeps commands and test-writing rules plus a child map."
  docs/contexts/coga-dev/testing/clean-install/macos-aws/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/contexts/coga-dev/testing/environment/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/contexts/coga-dev/testing/known-failures/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/contexts/coga-dev/testing/reviewer-environment/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/contexts/coga-dev/testing/verification/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/release-notes/format-migration-bridge.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/release-notes/retired-shared-log.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/format_bridge.py: "Contract pointer comment names the new owning leaf."
  src/coga/resources/templates/coga/bootstrap/close-merged/ticket.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Core keeps checkout policy, Git record, branch to merge and logs plus a child map."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/format-migration/SKILL.md: "New leaf split from coga/git."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md: "New leaf split from coga/git."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md: "New leaf split from coga/git."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/migrate-removed-statuses/ticket.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/migrate/ticket.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/migration-publish/README.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-enter/README.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-exit/README.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/README.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/run.py: "Contract pointer comment names the new owning leaf."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/session_publish.py: "Contract pointer comment names the new owning leaf."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/README.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/README.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/code/agent-merge.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/code/design-then-implement.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/code/with-review.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/code/with-self-review.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/docs/with-review.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/session.py: "Contract pointer comment names the new owning leaf."
  tests/conftest.py: "Contract pointer comment names the new owning leaf."
  tests/required_package_resources.txt: "Require the three new packaged coga/git leaves."
  tests/test_packaging.py: "Require the three new packaged coga/git leaves."
  tests/test_recurring_enter_exit.py: "Contract pointer comment names the new owning leaf."
review:
  reviewer: none
  kind: none
  status: pending
  detail: "Peer-review step not yet run."
checks:
  - command: "COGA_SESSION_ROOT=$PWD/coga TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q"
    status: passed
    head: df7cbd2afd144903fa65d2a76044614233148e0f
    base: 8946b75e3efcebee77931593100535f451847197
    detail: "Pop!_OS 24.04 (Linux 7.2.15), Python 3.12.12: 3184 passed, 27 skipped in 260s. Native Windows/macOS deferred to release."
  - command: "COGA_SESSION_ROOT=$PWD/coga PYTHONPATH=$PWD/src .venv/bin/python -m coga.validate --json --task split-or-size-exempt-the-three-oversized-topics"
    status: passed
    head: df7cbd2afd144903fa65d2a76044614233148e0f
    base: 8946b75e3efcebee77931593100535f451847197
    detail: "No issues. Repo-wide run shows pre-existing errors only on ticket idle-repo-issue (legacy skills: keys)."
  - command: "Ad-hoc relative-link and anchor checker over every changed Markdown file (scratch script)"
    status: passed
    head: df7cbd2afd144903fa65d2a76044614233148e0f
    base: 8946b75e3efcebee77931593100535f451847197
    detail: "All relative links and anchors resolve; context: refs checked by hand."
```
