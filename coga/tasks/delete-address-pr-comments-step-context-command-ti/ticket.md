---
title: 'Delete address-pr-comments: step context, command ticket and recurring job'
status: active
owner: nicktoper
created: 2026-12-19 15:46
agent: claude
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
---

## Description

Owner decision (2026-12-19, during reconcile-an-already-published-ticket-branch-witho): delete every form of address-pr-comments. Remove the step context coga/steps/code/address-pr-comments; the command ticket bootstrap/address-pr-comments and its `address-pr-comments` alias in src/coga/aliases.py; and the recurring job recurring/address-pr-comments, including its entry in src/coga/commands/update.py and this repo's coga/recurring/jobs.toml. Remove their tests (tests/test_step_context_address_pr_comments.py and the address-pr-comments cases in test_aliases, test_recurring, test_recurring_state, test_compose, test_validate, test_packaging, tests/required_package_resources.txt), and fix every doc that names them (coga/cli, coga/git, coga/extension-model, coga/notifications/producers, coga/changing-coga, coga-dev/current-direction). In code/with-review, code/with-self-review, code/design-then-implement and docs/with-review, keep the final owner-held `review` step but replace its context with a short inline instruction: the owner reviews and merges the PR, and the final bump closes the ticket; `coga close-merged` keeps working. Already-frozen tickets that reference the deleted context need a decision on how validate reports them.

## Context

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, stale notes, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal stub has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: active                         # CLI state: active, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
    agent: codex                           # Optional configured main agent; launch supplies the default if absent.
    contexts:                              # Optional knowledge to include in every launch; attach only what is needed.
      - service/retries
    workflow: code/with-review             # Bare reference or null; launch freezes it into the mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow and a non-empty Description must be in place before launch.
Creation with --workflow, or launching with a bare reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          contexts:                        # Optional procedure contexts for this step; else its inline section.
            - coga/steps/code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents launch while it is empty. Actual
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

Optional ## Blockers, ## Blocker reminders and ## Blocker checks are
CLI-maintained. Preserve blocker IDs, timestamps, actor names, resolved
answers, reminder fingerprints with last_reminded timestamps, and ask keys
with last_checked timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

pr: https://github.com/FastJVM/coga/pull/1391
reviewed: ec5fc8c874c5bdc1f254c97908feb43fdf2ed987
branch: coga/delete-address-pr-comments-step-context-command-
base: main
remote: origin

## Decisions

- Owner (2026-12-20, attended): delete all three forms. Frozen tickets that
  list `coga/steps/code/address-pr-comments` (124 here) are fixed
  by a new `bootstrap/migrate` step that drops the ref from frozen step
  `contexts:`; validate stays unchanged (plain `broken-context` until run).
  Ticket state lives on main, so the owner runs
  `coga launch bootstrap/migrate -- --apply` on main after merge.
- Also delete the live carrier `coga/recurring/address-pr-comments/ticket.md`
  and its test_packaging allowlist entry. `coga/git` names none of these.

## Handoff (implement)

- Done: all three forms deleted; the four workflows' `review` step has no
  context and uses the rewritten inline `## review`. New migrate step
  `drop-deleted-step-contexts` (bootstrap/migrate). Doc fixes also covered
  `coga/human-assist` ("review step context" wording).
- Migration dry run on this repo: 124 planned, 0 notes (the 125th grep hit is
  prose only). Applied on a scratch copy: diff is exactly 124 `contexts:` +
  124 item lines; validate then matches baseline (2 pre-existing
  `coga/git/session-publish` errors, no missing-step-instructions).
- Until migrate runs on main, validate on this branch shows 106 extra
  `broken-context` errors (validate skips some parked tickets).
- After merge (owner, on main): `coga launch bootstrap/migrate -- --apply`,
  then commit. This ticket's own frozen `review` context is among them.
- Sequencing: `add-a-command-that-addresses-comments-verifies-rev` is the
  replacement sweep and asks to order the two so a PR sweep always exists;
  owner said they don't use these, so no ordering constraint applied here.

## Peer review

- Owner agreed to a one-pass migration and a merge of origin/main to keep
  the published tip in history. The rebase script flattened that merge, so
  Codex restored the identical tree at ec5fc8c87 with both parents in history.
- Codex reproduced a lost `created:` timestamp and a loose ticket needing
  a second apply on 875998b20. Fixed both in ec5fc8c87 by planning against
  the backfilled text and writing at the post-move path. Both regression
  cases failed before the fix and passed afterward.
- An older repo with the previous default job selection reports
  `bad-recurring-template` on upgrade. Remove the stale enabled entry when
  using the package job. This repo already does so in the diff.

## PR

```yaml
title: "Delete address-pr-comments: step context, command ticket and recurring job"
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented the deletion and initial migration in 875998b20.
  Codex added the migration correction, regression tests and guidance in ec5fc8c87
  during peer review.
head: ec5fc8c874c5bdc1f254c97908feb43fdf2ed987
base: 20ace2eb2bbe9206afa033689ce350a3029dadbf
depth: skim
rationale: >-
  The full Linux suite and byte comparisons on 124 real snapshots and both
  legacy layouts cover the upgrade. Review the manual steps for existing repos.
implementation: >-
  Removes the address-pr-comments step context, command ticket, alias, recurring
  job, default selection and this repo's job entry and carrier. Four workflows
  retain an inline owner review gate compatible with close-merged. The new
  bootstrap/migrate step removes the obsolete frozen reference in the same
  pass as loose ticket conversion and creation timestamp recovery.
deviations: >-
  The owner chose to keep validation unchanged. Affected snapshots report
  broken-context until migration. The recurring routing test now exercises
  resolve-conflicts.
limitations: >-
  After merge, run coga launch bootstrap/migrate -- --apply on main with
  the upgraded package. The current repo has 124 affected snapshots.
  Flow-style lists require manual edits. Repos that enabled the bundled job
  must remove the stale jobs.toml entry unless they have a local definition.
  Native Windows and macOS verification is deferred to release.
files:
  coga/recurring/address-pr-comments/ticket.md: "Remove this repo's recurring carrier for the deleted job."
  coga/recurring/jobs.toml: "Drop the deleted job from this repo's selection."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Record the deletion under the human review gate decision."
  src/coga/aliases.py: "Remove the address-pr-comments default alias."
  src/coga/commands/update.py: "Remove the deleted job from the fresh recurring selection."
  src/coga/resources/templates/coga/bootstrap/address-pr-comments/ticket.md: "Delete the command ticket."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md: "Point the delegate example at resolve-conflicts."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "Drop the alias row entry and name the new migrate step."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md: "Leave resolve-conflicts as the shipped agent example."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/human-assist/SKILL.md: "Stop referring to a review step context."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md: "Drop the deleted template from the silent producers."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/address-pr-comments/SKILL.md: "Delete the step context."
  src/coga/resources/templates/coga/bootstrap/migrate/ticket.md: "Document frozen workflow migration and stale job selection cleanup."
  src/coga/resources/templates/coga/bootstrap/migrate/ticket.py: "Remove deleted refs from the planned ticket text, preserving backfill and moves."
  src/coga/resources/templates/coga/bootstrap/workflows/code/design-then-implement.md: "Inline owner review step."
  src/coga/resources/templates/coga/bootstrap/workflows/code/with-review.md: "Inline owner review step."
  src/coga/resources/templates/coga/bootstrap/workflows/code/with-self-review.md: "Inline owner review step."
  src/coga/resources/templates/coga/bootstrap/workflows/docs/with-review.md: "Inline owner review step."
  src/coga/resources/templates/coga/recurring/address-pr-comments/ticket.md: "Delete the recurring job."
  tests/required_package_resources.txt: "Stop requiring the deleted package resources."
  tests/test_aliases.py: "Remove the deleted alias cases."
  tests/test_compose.py: "Assert the review step composes the inline owner instruction."
  tests/test_migrate.py: "Cover one-pass moves and backfills, repeat runs, retained contexts and manual edits."
  tests/test_packaging.py: "Remove the deleted resources and wrapper test."
  tests/test_recurring.py: "Retarget the delegated routing test to resolve-conflicts."
  tests/test_recurring_state.py: "Drop the deleted job from the bundled list."
  tests/test_step_context_address_pr_comments.py: "Delete the step context test."
  tests/test_validate.py: "Drop the deleted delegate target case."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: ec5fc8c874c5bdc1f254c97908feb43fdf2ed987
  base: 20ace2eb2bbe9206afa033689ce350a3029dadbf
  detail: >-
    Codex reviewed all 28 paths independently of Claude's implementation
    session, traced workflow composition, close-merged, recurring selection,
    and migration order, then reviewed the corrected diff. Codex wrote and
    self-reviewed the correction for lost timestamps and a second required
    apply on loose tickets. Both regressions now pass. No open findings.
checks:
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: passed
    head: ec5fc8c874c5bdc1f254c97908feb43fdf2ed987
    base: 20ace2eb2bbe9206afa033689ce350a3029dadbf
    detail: >-
      Linux, Pop!_OS 24.04 LTS, Python 3.12.12. 3184 passed, 27 skipped,
      0 failed in 248.34s. The local Python 3.11 interpreter lacks pytest.
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q tests/test_migrate.py tests/test_compose.py tests/test_close_merged.py tests/test_recurring_state.py
    status: passed
    head: ec5fc8c874c5bdc1f254c97908feb43fdf2ed987
    base: 20ace2eb2bbe9206afa033689ce350a3029dadbf
    detail: >-
      Linux, Pop!_OS 24.04 LTS, Python 3.12.12.
      180 passed, 0 skipped, 0 failed in 18.86s.
  - command: >-
      COGA_COGA_OS_ROOT="$PWD/coga" "$py" src/coga/resources/templates/coga/bootstrap/migrate/ticket.py --apply
    status: passed
    head: ec5fc8c874c5bdc1f254c97908feb43fdf2ed987
    base: 20ace2eb2bbe9206afa033689ce350a3029dadbf
    detail: >-
      On a scratch export of HEAD using the checkout venv, dry run and apply
      agreed on 124 tickets. Each lost exactly the expected two lines.
      Second apply made no edits. "$py" -m coga.cli validate --json went
      from 106 extra broken-context errors to exactly the origin/main issues,
      including two pre-existing coga/git/session-publish errors.
  - command: .venv/bin/python src/coga/resources/templates/coga/bootstrap/migrate/ticket.py --apply
    status: passed
    head: ec5fc8c874c5bdc1f254c97908feb43fdf2ed987
    base: 20ace2eb2bbe9206afa033689ce350a3029dadbf
    detail: >-
      In a scratch workspace with a shared log, one directory ticket and
      one loose ticket both recovered their timestamps and lost the deleted
      step reference in the first apply. A second apply made no changes.
  - command: git diff --check origin/main...HEAD
    status: passed
    head: ec5fc8c874c5bdc1f254c97908feb43fdf2ed987
    base: 20ace2eb2bbe9206afa033689ce350a3029dadbf
    detail: "No whitespace errors."
```
