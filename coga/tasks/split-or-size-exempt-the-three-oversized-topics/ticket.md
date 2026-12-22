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
step: 4 (review)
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

pr: https://github.com/FastJVM/coga/pull/1387
branch: coga/split-or-size-exempt-the-three-oversized-topics
base: main
remote: origin
reviewed: 7a5b2f9cce24d4180b7de47593a7fe2b01305323

## Decisions

- 2026-12-19, owner (attended): split both remaining oversized topics.
  - coga-dev/testing: move Known suite failures, Verification tiers and
    receipts, Reviewer test environment into child leaves.
  - coga/git: core keeps checkout policy, Git record, branch to merge, logs;
    new leaves git/step-scripts (branch scripts, coga sync, recurring
    scripts), git/session-publish, git/format-migration.
- After #1339 and the link update, coga/configuration fits all thresholds
  at 9,678 bytes, 2,419 estimated tokens and 174 lines.
- Owner approved one more testing leaf (environment) so the parent fell under
  threshold, and adding coga/git/session-publish to the two active
  session-publish tickets that attached coga/git.
- During peer review the owner confirmed keeping both additions and using
  the branch package until the installed CLI includes the new topic. The
  owner authorized a push leased against the verified remote ticket tip
  df7cbd2afd144903fa65d2a76044614233148e0f after the required rebase.

## Handoff

The required rebase preserved the implementation patch. Codex reviewed
f547b978d7c2c6ed42495db5a4f84223c101dfd3 on base
07d80ab179b178b2369813c082da1ac9c8bb7418 and ran
`COGA_SESSION_ROOT=$PWD/coga TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q`
on Pop!_OS 24.04 LTS, Linux 7.2.15, Python 3.12.12. The run took 288.50s
with 3,184 passed, 27 skipped and 0 failed. Review commit 7a5b2f9cc
corrects seven references and removes two duplicate headings. The explicit
lease succeeded. The remote branch matches the approved head in `## Dev`.

For the two session-publish tickets, export `src/coga` from 7a5b2f9cc to
scratch with `git archive` and set `PYTHONPATH` to the extracted absolute
`src` path for the launch. This keeps the package available across branch
switches. Both scoped checks passed with that package. The installed CLI
alone reported `broken-context` for each.

## PR

```yaml
title: Split the oversized coga-dev/testing and coga/git topics into leaves
author: claude
author_evidence: "Attended implement session run by Claude Opus 5.5 (coga launch 22fd8a3c)."
head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
base: 07d80ab179b178b2369813c082da1ac9c8bb7418
depth: deep
rationale: >-
  Repo-wide validation still fails on idle-repo-issue. A separate check
  on the base reproduced all five errors. Review the package dependency
  for the two tickets that use the new session publishing topic.
implementation: >-
  Split coga-dev/testing into a 145-line parent and four local topics
  covering environment, verification, known failures and reviewer runs.
  Split coga/git into a 129-line parent and three packaged topics covering
  step scripts, session publishing and format migration. Updated the
  indexes, links, contract references and packaging tests. All three
  original topics and seven new topics fit the size limits.
deviations: >-
  The owner chose an additional testing environment topic to keep the
  parent within limits. Configuration needed only a link update after
  #1339. Review also corrected the autofix reference to the recurring
  runner that actually publishes those changes.
limitations: >-
  Known failures (38 lines) and reviewer environment (13 lines) are
  below the suggested length. Native Windows and macOS checks are
  deferred to release. The installed CLI lacks coga/git/session-publish.
  The owner chose to keep the new ref on session-publish-refuses-a-carried-ticket-on-its-ow
  and session-publish-refuses-mergeable-state-on-a-stale and use the branch
  package for those launches. Both tickets validate with that package.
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
  docs/contexts/coga-dev/testing/environment/SKILL.md: "New local development topic split from coga-dev/testing."
  docs/contexts/coga-dev/testing/known-failures/SKILL.md: "New local development topic split from coga-dev/testing."
  docs/contexts/coga-dev/testing/reviewer-environment/SKILL.md: "New local development topic split from coga-dev/testing."
  docs/contexts/coga-dev/testing/verification/SKILL.md: "New local development topic split from coga-dev/testing."
  docs/release-notes/format-migration-bridge.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  docs/release-notes/retired-shared-log.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/format_bridge.py: "Contract pointer comment names the new owning leaf."
  src/coga/resources/templates/coga/bootstrap/close-merged/ticket.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md: "Direct workflow script readers to the step scripts topic."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Core keeps checkout policy, Git record, branch to merge and logs plus a child map."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/format-migration/SKILL.md: "New leaf split from coga/git."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md: "New leaf split from coga/git."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md: "New leaf split from coga/git."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "Point branch switching guidance to the step scripts topic."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/autofix/SKILL.md: "Point to the recurring runner that publishes autofix changes."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md: "Link pre-conversion branch recovery to the step scripts topic."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/migrate-removed-statuses/ticket.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/migrate/ticket.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/code/merge-pr/README.md: "Point failed exit recovery to the step scripts topic."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/migration-publish/README.md: "Inbound link or contract pointer retargeted to the leaf that now owns the section."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/migration-publish/run.py: "Name the format migration topic in the module docstring."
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
  reviewer: codex
  kind: independent
  status: passed
  head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
  base: 07d80ab179b178b2369813c082da1ac9c8bb7418
  detail: >-
    Codex (GPT-6) reviewed the full 56-file diff independently of Claude's
    implementation session. Codex wrote and rechecked the documentation
    corrections in 7a5b2f9cc. Compared every moved section with the base,
    inspected recovery links, context lookup, package inventory, Python
    syntax trees and workflow metadata. No unresolved findings in the
    branch diff. The unrelated validation failures also occur on the base.
checks:
  - command: "COGA_SESSION_ROOT=$PWD/coga TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q"
    status: passed
    head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
    base: 07d80ab179b178b2369813c082da1ac9c8bb7418
    detail: "Pop!_OS 24.04 LTS (Linux 7.2.15), Python 3.12.12. 3,184 passed, 27 skipped, 0 failed in 297.11s. Python 3.11 floor and native Windows and macOS evidence deferred to release."
  - command: "git diff --check origin/main..HEAD"
    status: passed
    head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
    base: 07d80ab179b178b2369813c082da1ac9c8bb7418
    detail: "No whitespace errors."
  - command: "PYTHONPATH=$PWD/src .venv/bin/python \"$TMPDIR/peer_compare.py\""
    status: passed
    head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
    base: 07d80ab179b178b2369813c082da1ac9c8bb7418
    detail: "Scratch section comparison and size audit. All ten topics resolve with valid names and descriptions. No substantive loss in moved sections. Configuration measures 174 lines, 9,678 bytes and 2,419 estimated tokens."
  - command: "PYTHONPATH=$PWD/src .venv/bin/python \"$TMPDIR/peer_links.py\""
    status: passed
    head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
    base: 07d80ab179b178b2369813c082da1ac9c8bb7418
    detail: "Scratch link checker resolved 407 links in 47 changed Markdown files, including 113 anchors and 10 context refs."
  - command: "COGA_SESSION_ROOT=$PWD/coga PYTHONPATH=$PWD/src .venv/bin/python -m coga.validate --json"
    status: failed
    head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
    base: 07d80ab179b178b2369813c082da1ac9c8bb7418
    detail: "Only idle-repo-issue failed. Its frozen workflow uses four legacy skills keys and lacks implement instructions. The same five errors reproduced on the base."
  - command: ".venv/bin/python \"$TMPDIR/peer_diff.py\""
    status: passed
    head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
    base: 07d80ab179b178b2369813c082da1ac9c8bb7418
    detail: "Scratch comparison confirmed matching base validation errors, unchanged workflow metadata and unchanged executable Python apart from the three required context names in the packaging test."
  - command: "COGA_SESSION_ROOT=$PWD/coga PYTHONPATH=$PWD/src .venv/bin/python -m coga.validate --json --task split-or-size-exempt-the-three-oversized-topics"
    status: passed
    head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
    base: 07d80ab179b178b2369813c082da1ac9c8bb7418
    detail: "Branch package returned no issues."
  - command: "COGA_SESSION_ROOT=$PWD/coga PYTHONPATH=$PWD/src .venv/bin/python -m coga.validate --json --task session-publish-refuses-a-carried-ticket-on-its-ow"
    status: passed
    head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
    base: 07d80ab179b178b2369813c082da1ac9c8bb7418
    detail: "Branch package returned no issues."
  - command: "COGA_SESSION_ROOT=$PWD/coga PYTHONPATH=$PWD/src .venv/bin/python -m coga.validate --json --task session-publish-refuses-mergeable-state-on-a-stale"
    status: passed
    head: 7a5b2f9cce24d4180b7de47593a7fe2b01305323
    base: 07d80ab179b178b2369813c082da1ac9c8bb7418
    detail: "Branch package returned no issues."
```
