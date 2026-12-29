---
title: Add the coga merge PR helper
status: canceled
owner: nicktoper
created: 2026-11-24 12:37
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
  - name: review-design
    assignee: owner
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
    assignee: owner
contexts:
- coga-dev/principles
agent: claude
---

## Description

Add a `bootstrap/merge` command ticket exposed through the `coga merge`
alias. It processes open PRs in the current repository, addresses review
feedback, resolves merge conflicts where it can verify the resolution, and
merges PRs whose final head meets the repository's merge requirements.
Invoking `coga merge` supplies the operator's approval to merge eligible PRs,
including PRs at a Coga owner review step. GitHub's protection rules still
apply. Report the outcome for each PR, including the reason a PR remains open.

## Context

Use the existing `bootstrap/address-pr-comments` and
`bootstrap/resolve-conflicts` command tickets as the starting points for
reading review feedback, verifying fixes, and safely updating PR branches.
Both are package-owned under
`src/coga/resources/templates/coga/bootstrap/`. The `code/merge-pr` skill
shows how a Coga workflow pins the reviewed head, checks it, and merges it.
The command-ticket and alias pattern is documented in `Choosing a home` and
`Aliases` in `coga/extension-model`
(`src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md`).
Read `Code review gate` and `Obligations the merge does not discharge` in
`coga/workflows`
(`src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md`)
and `Branch to merge` in `coga/git`
(`src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md`)
for the current owner gate and ticket closure contract.

Define what counts as addressed review feedback and what sends a PR back
to the human. Recheck the PR and its required checks and reviews after any
fix or conflict resolution, and merge the exact verified head. Define PR
eligibility, including fork and draft handling. The comment sweep currently
skips conflicting PRs, so design the order of operations for a PR that needs
both fixes. Account for outstanding ticket obligations before merging a
Coga-linked PR and define how the ticket advances or closes. Verify a batch
with a PR that needs both kinds of fix, an owner-gated PR that can merge on
explicit invocation, and a PR held open by a required check or GitHub review.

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
      steps:
        - name: open-branch
          run: git/open-branch               # Local-first skill directory containing run.py.
          assignee: agent
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (open-branch)                    # One-based position plus name; CLI removes this on completion.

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

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/add-the-coga-merge-pr-helper
base: main
remote: origin

## Design findings (2026-12-22)

- `coga merge-prs` (`bootstrap/merge-prs/ticket.md`, #1389, made manual-only
  in #1401) already does most of this ticket: feedback, verification, review,
  owner-gate merges, exact-head merge, draft/fork rules, per-PR report, and
  closure through `coga close-merged`.
- Unmet: conflict resolution. `merge-prs` reports `conflicting` and skips by
  design ("Rebasing is not this command's job"); `coga resolve-conflicts`
  owns rebases. The command is also not spelled `coga merge`.
- `bootstrap/address-pr-comments`, cited in the Context, was deleted 2026-12-20.
- Owner decision (2026-12-22, in session): cancel as superseded by `merge-prs`.
  Conflicting PRs keep the two-command path: `coga resolve-conflicts`, then
  `coga merge-prs`. Folding rebases into `merge-prs` and renaming it were declined.

## Retro

status: processed
skill: retro/done-ticket
result: knowledge-pr
title: New context: changes the owner declined
