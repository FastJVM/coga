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
step: 4 (review)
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

## Dev

pr: https://github.com/FastJVM/coga/pull/1386
branch: coga/reconcile-an-already-published-ticket-branch-wit
base: main
remote: origin
reviewed: 1e2363c8e5418a06bfb98fee0ea4d00d2034981d

## Decision (owner, 2026-12-19, attended)

Keep rebase as the only reconcile, even on an already-pushed branch. The owner
does not care whether the branch is published, nor about guarding `main`
("we can revert"). So: no `run.py merge`, no rebase refusal, no main-ancestry
check. Root cause of the two peer-review struggles: `git/ticket-exit` pushed
plainly, so a rebased published branch was rejected; reviewers merged the old
tip back in, and a later rebase replayed it.

The owner approved adding Git's inclusion check during peer review.
`git/ticket-exit` uses `--force-with-lease=refs/heads/<branch>` with
`--force-if-includes`. An explicit expected OID would disable that check.
`coga/git` and the ticket-enter README say to rebase even when pushed and
never merge the old tip back. PR #1339 already merged.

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

## Peer review

Codex reproduced an overwrite on the original patch in a disposable repository.
After another clone pushed a commit, a fetch advanced the tracking ref. Enter
accepted the older local branch and exit pushed it over the other commit even
with no local edits. The fetched case failed on the original patch and passed
after Codex's correction in 1e2363c8e. Repeating the two-clone reproduction
with Git 2.43.0 confirmed exit refused the overwrite, preserved the remote
commit, and succeeded after fast-forwarding the local branch.

## PR

```yaml
title: Let ticket-exit replace a rebased branch's published tip
author: claude
author_evidence: >-
  Claude (claude-opus-5-5) implemented the original change in launch
  73cad168-1987-4829-9691-9ddb90d1e715. Codex wrote the owner-approved
  inclusion check, regression coverage and related guidance during review.
head: 1e2363c8e5418a06bfb98fee0ea4d00d2034981d
base: a94e370684a267cd42b5d5f291717d5dde24430f
depth: deep
rationale: >-
  This changes when a published ticket branch can be rewritten. Inspect
  the branch-scoped lease and the reflog check together.
implementation: >-
  Rebase a published ticket branch onto its base without merging its old tip
  back in. On exit, Git checks the ticket branch with --force-with-lease and
  --force-if-includes. A fetch alone cannot authorize replacing another
  contributor's new commit. The base publication path is unchanged.
deviations: >-
  The owner chose rebase over the proposed merge. During review the owner
  approved using a tracking-ref lease with an inclusion check because
  specifying an expected OID disables that check.
limitations: >-
  Rewrites require Git support for --force-if-includes and sufficient local
  branch reflog history. Manual recovery of a stale ticket layout still
  permits a merge before re-entry. The separate address-pr-comments step
  retains its ancestor check pending delete-address-pr-comments-step-context-command-ti.
  Native Windows and macOS verification is deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/run.py: >-
    Apply the lease and inclusion check to the ticket branch push.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: >-
    Explain reconciliation, competing pushes and the reflog requirement.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/README.md: >-
    Explain how to reconcile a published branch and link to the exit contract.
  tests/test_ticket_enter_exit.py: >-
    Exercise a published rebase and rejection of both fetched and unfetched
    competing pushes against real Git remotes.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 1e2363c8e5418a06bfb98fee0ea4d00d2034981d
  base: a94e370684a267cd42b5d5f291717d5dde24430f
  detail: >-
    Codex reviewed Claude's implementation independently and self-reviewed
    the correction in 1e2363c8e. Reviewed the full four-file diff after
    reconciliation, traced enter, rebase, exit and sync, and tested with two
    clones. The original lease allowed a fetched commit to be overwritten.
    The corrected push preserved that commit and allowed a published
    rebase. No unresolved findings.
checks:
  - command: "PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider"
    status: passed
    head: 1e2363c8e5418a06bfb98fee0ea4d00d2034981d
    base: a94e370684a267cd42b5d5f291717d5dde24430f
    detail: >-
      Pop!_OS 24.04 LTS Linux, Python 3.12.12, Git 2.43.0.
      3187 passed, 27 skipped, 0 failed in 247.88s.
  - command: "PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_ticket_enter_exit.py -k 'exit_replaces_the_published_tip or exit_lease_rejects'"
    status: passed
    head: 1e2363c8e5418a06bfb98fee0ea4d00d2034981d
    base: a94e370684a267cd42b5d5f291717d5dde24430f
    detail: >-
      Pop!_OS 24.04 LTS Linux, Python 3.12.12, Git 2.43.0.
      3 passed, 0 skipped, 0 failed, 40 deselected in 2.55s.
  - command: '.venv/bin/coga validate --task "$COGA_TASK_SLUG" --json'
    status: passed
    head: 1e2363c8e5418a06bfb98fee0ea4d00d2034981d
    base: a94e370684a267cd42b5d5f291717d5dde24430f
    detail: "One ticket validated, no issues."
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 1e2363c8e5418a06bfb98fee0ea4d00d2034981d
    base: a94e370684a267cd42b5d5f291717d5dde24430f
    detail: "No whitespace errors in the branch diff."
```
