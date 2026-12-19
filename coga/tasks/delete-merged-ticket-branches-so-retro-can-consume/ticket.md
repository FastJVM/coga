---
title: Delete merged ticket branches so Retro can consume done tickets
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

Filed by Dream run recurring/dream, period 2026-W50, Phase 4/6, class gap. In this repo GitHub's `delete_branch_on_merge` is false, and no Coga context or skill (coga/git "Branch to merge", code/merge-pr) deletes a ticket's branch after its PR merges. Merged heads therefore stay on origin. Examples: coga/remove-the-in-progress-status (PR #1307 merged 2026-12-01), coga/simplify-6-remove-recurring-clone-scope (#1333), fix-google-skills-helper-paths (#1277). Dream's Phase 4 eligibility rule treats any recorded `branch:` still on the remote as a live checkout. In W50 every one of the 33 done tickets was ineligible, Retro consumed none, and all became `done+checkout` retirement debt. Decide the remedy. Options: enable "Automatically delete head branches" on the repo, which is a repo-settings change the owner makes; have the final bump / merge step or code/merge-pr delete the merged remote branch; or let Retro treat a branch whose PR is merged and whose tip is an ancestor of the base as not live. Then record the rule in coga/git and, if it changes eligibility, in the Dream template and retro/done-ticket. Related open draft: v1/close-tickets-whose-pr-merged. After the fix, the existing merged heads (about 33) still need a one-time cleanup.

### Second repo: magicator2 (2026-12-18)

The same thing happens in `manycore-com/magicator2`, which also has `delete_branch_on_merge` off. A Dream run on 2026-12-18 (repo-local template, already using the live-checkout rule from magicator2 PR #1135) deleted 63 of 84 done tickets and kept 21:

- **11 kept only because their recorded branch is still on origin, although its tip is already an ancestor of `origin/main`** (fully merged). Examples: `core/0-gate/3-run-the-gate-as-a-workflow-step` (`coga/core-0-gate-3-run-the-gate-as-a-workflow-step`), `core/0-gate/2-weekly-slow-suite-on-aws`, `slice-eval/attribute-retained-gains-against-conventional-pred` (`claude/slice-c2-regression-cause`), `autofix/fix-blocker-reminders-ticket-py-import-of-removed`.
- 8 have a processed `## Retro` marker and are waiting for their knowledge PRs (expected).
- 1 has an unmerged branch on origin, so it is really live (`core/0-gate/check-the-weekly-full-suite-report-every-monday-as`).
- 1 has no branch and no marker, and it is unclear why it was kept (`repo-maintenance/enable-the-recurring-autofix-job`). Worth checking when you change eligibility.

The third option (a branch whose tip is an ancestor of the base is not live) would have cleared all 11 without a repo-settings change or a branch deletion, and it also covers repos whose owner leaves auto-delete off. Whatever remedy is chosen, magicator2's repo-local Dream override, `coga/recurring/dream/ticket.md` Phase 4, needs the same change. Note that `retire-canceled-tickets-automatically-dream-phase` is editing Dream's Phase 4 at the same time: rebase on it, or coordinate with it.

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

pr: https://github.com/FastJVM/coga/pull/1380
branch: coga/delete-merged-ticket-branches-so-retro-can-consu
base: main
remote: origin
reviewed: 954d12e867f3ed0d7d620e5f8c2dbb1e6a7f85fe

## Decision

Use the ancestor rule for Dream Phase 4. A branch is harmless only when
all local and remote tips are in the fetched base history. No branch
deletions, PR lookup for merge status or repository setting changes are
needed. Squash and rebase merges can leave the original tip live.

## Peer review

Codex reviewed Claude's implementation at b4886448 against 4557a2d9.
The original branch lookup could miss a live tip on a recorded remote
different from the default. The correction uses the same remote for both
probes, requires ancestry for every distinct tip and clarifies that Dream
selects sources before Retro isolation. Rebased onto 54d34892. The rebase
duplicated the published patch under a new OID. Resolved the history merge
against the published parent by verifying its src and tests match 1d2157f0
and keeping the reviewed files. The resulting tree matches 4a54a01e8
exactly and the published branch can fast-forward.

Read-only census of unparked done tickets including nested groups at
54d34892, using the first Dev branch per ticket and exact local and
ls-remote OIDs against recorded bases. Of 51 with a remote head, 48 pass
the branch gate and 3 stay live. Of 6 local-only, 1 passes and 5 stay live.
For v1/no-weird-state-in-personal-dir the local tip a0ecf861 is in main
and remote dec902b1 is outside it, so the branch stays live. These are
branch checks only. Worktrees, open PRs and source presence still matter.

Coordination with retire-canceled-tickets-automatically-dream-phase at
fa75b1f1: git merge-tree produced 05bccf11 without conflicts. On a scratch
export of that combined tree, the two Dream template test files passed
(30 passed in 0.15s, Pop!_OS 24.04, Python 3.12.12) once the export included
the required coga/tasks/_v2/README.md fixture.

Implementation receipt retained for b4886448c1cf4ab44e8b01f9057f386f58664e36
against 4557a2d939f0fbad4d362918819ac53d697fc843. Claude reported
`TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider`
on Linux 7.2.15, Python 3.12.12, 3185 passed, 27 skipped in 223.5s.
The PR record below covers the final reviewed revision.

## magicator2 follow-up

No grant to write a sibling checkout in this launch. Attached
`magicator2-dream.patch` for that repository's local override. Verified
`git apply --check` and applied it to a scratch copy of the template,
blob b9b957970a5b5a069a9336c2486f6b72924d21f2 on main at 856caa72.
Against the local snapshot 66096491 the reported 11 merged and one
unmerged remote branch reproduce. No branch cleanup is required for Retro.

The owner follow-up at `repo-maintenance/retire-dream-2026-12-18-retirement-debt-and-unbloc`
explains the autofix ticket. A citation in owner-controlled `coga/coga.toml`
line 156 needs an owner decision before deletion. This is independent of
branch eligibility.

## PR

```yaml
title: Let Dream process done tickets with fully merged branches
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented the change in the implement session.
  Codex corrected the remote selection, Retro handoff and tests during review.
head: 954d12e867f3ed0d7d620e5f8c2dbb1e6a7f85fe
base: 54d34892af04c60dde6097b6586a256fef5b8974
depth: skim
rationale: >-
  Review the ancestry rule because it widens the set of tickets Retro can
  delete. The Linux suite, template contracts and read-only checks of actual
  Git tips cover this prompt change. No Python runtime behavior changed.
implementation: >-
  Dream checks every distinct local and remote branch tip against the freshly
  fetched base, using the ticket's recorded remote and base with defaults for
  missing fields. Any unmerged tip or failed probe blocks Retro. Other
  eligibility checks still apply. Retro leaves the branches intact.
deviations: >-
  Used ancestry alone for the branch check. No PR merge lookup, automatic
  branch deletion or repository setting change is required.
limitations: >-
  Squash and rebase merges can leave tips outside the base history. The
  magicator2 override needs a separate change. Its patch is attached to the
  ticket. No live Dream cleanup was run. Windows and macOS checks are deferred
  to release.
files:
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Defines branch eligibility and failed probe handling in Phase 4."
  src/coga/resources/templates/coga/recurring/dream/scan/knowledge-scan.md: "Aligns knowledge routing with Phase 4."
  src/coga/resources/templates/coga/recurring/dream/retro-done-ticket.md: "Explains why the isolated worker accepts merged branches."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Explains branch retention and links to Dream."
  tests/test_dream_worker_templates.py: "Checks the rule across the four prompt surfaces."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 954d12e867f3ed0d7d620e5f8c2dbb1e6a7f85fe
  base: 54d34892af04c60dde6097b6586a256fef5b8974
  detail: >-
    Codex reviewed the full diff against main in a separate session with no
    implementation-session overlap. Found and corrected the configured versus
    recorded remote mismatch and missing Retro guidance, then re-reviewed
    those edits and the resulting tree. Checked divergent local and remote tips,
    legacy defaults, worktree and open PR exclusions, and failed probes.
    No unresolved findings on this diff.
checks:
  - command: "TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider"
    status: passed
    head: 954d12e867f3ed0d7d620e5f8c2dbb1e6a7f85fe
    base: 54d34892af04c60dde6097b6586a256fef5b8974
    detail: "Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 3185 passed, 27 skipped in 236.16s (0:03:56), 0 failures."
  - command: "TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_dream_worker_templates.py tests/test_dream_retro_template.py"
    status: passed
    head: 954d12e867f3ed0d7d620e5f8c2dbb1e6a7f85fe
    base: 54d34892af04c60dde6097b6586a256fef5b8974
    detail: "Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 28 passed, 0 skipped, 0 failed in 0.14s."
  - command: "git diff --check origin/main...HEAD"
    status: passed
    head: 954d12e867f3ed0d7d620e5f8c2dbb1e6a7f85fe
    base: 54d34892af04c60dde6097b6586a256fef5b8974
    detail: "No whitespace errors."
  - command: "git merge-tree --write-tree HEAD origin/coga/retire-canceled-tickets-automatically-dream-phas"
    status: passed
    head: 954d12e867f3ed0d7d620e5f8c2dbb1e6a7f85fe
    base: 54d34892af04c60dde6097b6586a256fef5b8974
    detail: "Merged cleanly in memory with fa75b1f14390004519066305ae1d017dcde52a22."
```
