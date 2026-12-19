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
step: 2 (peer-review)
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

branch: coga/delete-merged-ticket-branches-so-retro-can-consu
base: main
remote: origin

## Decision

Remedy: option 3 — a recorded branch whose every tip is an ancestor of
`<remote>/<base>` is **merged**, not live, for Dream Phase 4 eligibility. Why:
needs no repo-settings change or branch deletion, works for any repo that keeps
head branches (coga, magicator2), and loses nothing since a merged tip has no
unique work. Squash/rebase merges stay live (tip not an ancestor) — the
conservative side. Coga still does not delete merged branches; `coga/git`
"Branch to merge" now says so and calls deletion optional hygiene.

Evidence (2026-12-18, `git fetch origin`): of 28 done tickets in this repo whose
recorded branch is still on origin, 27 have tips that are ancestors of
`origin/main` (this repo merges with merge commits). The one exception is
`warn-when-coga-delete-or-coga-retire-leaves-a-live` (its branch is not in main,
so it is correctly live).

Coordination: `retire-canceled-tickets-automatically-dream-phase` (PR at review)
rewrites Phase 4 around the live-checkout bullet but leaves that bullet's
text unchanged. This change edits only that bullet plus one line in the
knowledge-scan `source: done` rule, so the two PRs should conflict little or not at all.

## Remaining work (outside this PR)

- magicator2's repo-local Dream override `coga/recurring/dream/ticket.md`
  Phase 4 needs the same "live unless merged" text. It is in another repo, so
  the owner or an agent there must apply it.
- One-time cleanup of the existing merged heads (~33) is no longer needed for
  Retro. Deleting them on origin is optional, outward-facing hygiene for the
  owner (or turn on "Automatically delete head branches").
- magicator2's `repo-maintenance/enable-the-recurring-autofix-job` (no branch,
  no marker, kept) is unexplained by this rule; check it on the next Dream run there.

## PR

```yaml
title: Treat merged ticket branches as not live for Dream Retro
author: claude
author_evidence: Implement step run by Claude Opus 5.5 under coga launch (megalaunch).
head: b4886448c1cf4ab44e8b01f9057f386f58664e36
base: 4557a2d939f0fbad4d362918819ac53d697fc843
depth: skim
rationale: >-
  Template/context wording change that widens Dream Phase 4 eligibility to merged
  branches; read the Phase 4 bullet and the coga/git paragraph. No Python behavior changes.
implementation: >-
  Dream Phase 4 counts a recorded branch found locally or on the remote as live
  unless every tip is an ancestor of the fetched <remote>/<base> (git merge-base
  --is-ancestor, recorded remote/base or configured defaults). The knowledge-scan
  source: done rule and coga/git Branch to merge state the same rule; coga/git
  says Coga does not delete merged branches and deletion is optional.
deviations: >-
  Chose the ancestor rule over deleting branches or a repo-settings change, so
  the existing merged heads need no cleanup for Retro.
limitations: >-
  Squash- or rebase-merged branches stay live. magicator2's repo-local Dream
  override is not updated here. Native Windows/macOS verification deferred to release.
files:
  src/coga/resources/templates/coga/recurring/dream/ticket.md: Phase 4 live-checkout rule exempts merged branches.
  src/coga/resources/templates/coga/recurring/dream/scan/knowledge-scan.md: source done classification matches the merged rule.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: Records that Coga keeps merged branches and treats them as not live.
  tests/test_dream_worker_templates.py: Pins the merged-branch rule in Dream, knowledge scan and coga/git.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Independent review is the next workflow step (peer-review).
checks:
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: b4886448c1cf4ab44e8b01f9057f386f58664e36
    base: 4557a2d939f0fbad4d362918819ac53d697fc843
    detail: "Ubuntu (Linux 7.2.15), Python 3.12.12: 3185 passed, 27 skipped in 223.5s."
```
