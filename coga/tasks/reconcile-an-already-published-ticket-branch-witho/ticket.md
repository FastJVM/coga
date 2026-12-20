---
title: Reconcile an already-published ticket branch without replaying it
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

Filed by Dream run recurring/dream, period 2026-W50, Phase 2 knowledge scan (shard ks-13), class gap. Two independent peer-review handoffs hit the same struggle: the prescribed reconcile rebase ran on a ticket branch whose implementation was already pushed, tried to replay the published commits, and had to be aborted and restored. See coga/tasks/simplify/1-simplify-recurring-around-copied-run-tickets/ticket.md `## Peer review` and coga/tasks/simplify/7-prepare-recurring-checkout-and-dedupe-all-by-rep/ticket.md `## Peer review handoff`. The owning guidance does not cover this case. coga/git (src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md:60-66) says to always reconcile with `git/ticket-enter/run.py rebase`. The ticket-enter skill's "Rebase onto the base" section covers only a failed rebase plus `run.py restore <ref>`. The only merge-instead-of-rebase hint (git/SKILL.md near line 92) is scoped to loose-ticket recovery. Decide the guidance and whether ticket-enter should detect it. Proposed: when `<remote>/<branch>` already carries the implementation, do not rebase. Abort a rebase that would replay published commits, restore with `run.py restore <ref>`, and reconcile by merging `<remote>/<base>` (keeping the published tip an ancestor) so the branch push stays a fast-forward. Update ticket-enter and link it from coga/git. Open PR #1339 edits coga/git; coordinate with it.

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

branch: coga/reconcile-an-already-published-ticket-branch-wit
base: main
remote: origin

## Decision (owner, 2026-12-19, attended)

Keep rebase as the only reconcile, even on an already-pushed branch. The owner
does not care whether the branch is published, nor about guarding `main`
("we can revert"). So: no `run.py merge`, no rebase refusal, no main-ancestry
check. Root cause of the two peer-review struggles: `git/ticket-exit` pushed
plainly, so a rebased published branch was rejected; reviewers merged the old
tip back in, and a later rebase replayed it.

Fix: `git/ticket-exit` pushes with
`--force-with-lease=refs/heads/<branch>:<last seen remote-tracking tip>`
(empty when none), so a rebased branch replaces its published tip and a push
from elsewhere rejects. Docs: `coga/git` ("Branch to merge", exit step 1) and
the ticket-enter README say rebase even when pushed and never merge the old tip
back. PR #1339 already merged; nothing to coordinate.

Kept deliberately: the stale-tree recovery's "or merge once pushed" advice in
`coga/git` and `refuse_stale_tree` — that path rebases by hand with no exit push
before the next `enter`, whose `refuse_diverged` would refuse a rebased branch.

`coga/steps/code/address-pr-comments` §3 still requires an ancestor proof
before its own push. Owner decision (2026-12-19): delete address-pr-comments
entirely (step context, command ticket and alias, recurring job), keep an inline
owner `review` gate, in a separate ticket:
`delete-address-pr-comments-step-context-command-ti`. Left unchanged here.
Its replacement, one sweep over every open PR that addresses comments, verifies
checks, reviews and merges, runnable as a daily recurring job, is filed as
`add-a-command-that-addresses-comments-verifies-rev`.

## PR

```yaml
title: Let ticket-exit replace a rebased branch's published tip
author: claude
author_evidence: >-
  Implement session ran as Claude (claude-opus-5-5) under coga launch
  73cad168-1987-4829-9691-9ddb90d1e715, attended by the owner, who chose the design.
head: c6b4f687ca2278433db6e5df52cde3759bcb9d5b
base: 84f51fcbad9b8bf71aff828bfd3928ec204ac881
depth: deep
rationale: >-
  Changes the exit script's branch push from a plain push to a force-with-lease
  push, so it now overwrites a published branch tip. Small diff, but it changes
  overwrite rules; inspect the lease expression and the docs' new rebase guidance.
implementation: >-
  git/ticket-exit pushes the ticket branch with
  --force-with-lease=refs/heads/<branch>:<last seen remote-tracking tip> (empty
  expectation when no tracking ref exists), still only when the remote lacks the
  local tip. coga/git and the ticket-enter README now say to rebase even when the
  branch is already pushed and never to merge the old tip back in.
deviations: >-
  The ticket proposed merging <remote>/<base> into a published branch; the owner
  rejected that in session (publication does not matter, and main can be
  reverted), so rebase stays the only reconcile and exit replaces the tip.
limitations: >-
  The stale-tree recovery advice keeps "or merge once pushed", because that path
  rebases by hand and enter's divergence refusal runs before any exit push.
  address-pr-comments still requires an ancestor proof before its own push; the
  owner chose to delete that step in the separate ticket
  delete-address-pr-comments-step-context-command-ti.
files:
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/run.py: >-
    Leased branch push that lets a rebased branch replace its published tip.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: >-
    Reconcile guidance rebases even when pushed; exit step 1 documents the lease.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/README.md: >-
    Rebase section says to rebase a pushed branch and not merge the old tip back.
  tests/test_ticket_enter_exit.py: >-
    Rebase after publish replaces the remote tip with no merge commit; the lease
    rejects a branch push this checkout has not seen.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: "The code/with-review peer-review step follows this handoff."
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: c6b4f687ca2278433db6e5df52cde3759bcb9d5b
    base: 84f51fcbad9b8bf71aff828bfd3928ec204ac881
    detail: >-
      3186 passed, 27 skipped (run on the identical tree before commit; the
      rebase onto origin/main was a no-op). The new replace-tip test fails
      against the old plain push.
  - command: .venv/bin/coga validate --json
    status: passed
    head: c6b4f687ca2278433db6e5df52cde3759bcb9d5b
    base: 84f51fcbad9b8bf71aff828bfd3928ec204ac881
    detail: >-
      153 ok; the only errors are pre-existing on the unrelated ticket
      idle-repo-issue (legacy skills keys), untouched by this change.
```
