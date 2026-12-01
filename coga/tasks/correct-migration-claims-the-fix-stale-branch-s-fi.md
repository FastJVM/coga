---
title: Correct migration claims the fix-stale branch's files still make
status: in_progress
owner: nicktoper
workflow:
  name: code/with-review
  steps:
  - name: open-branch
    skills: []
    assignee: agent
    requires: branch
    run: git/open-branch
  - name: implement
    skills:
    - code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    skills:
    - code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    skills: []
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    skills:
    - code/address-pr-comments
    assignee: owner
step: 5 (review)
agent: claude
---

## Description

Filed by Dream recurring/dream, period 2026-W48 (run 20261125T175534Z), Phase 6 disposition of Phase 2 knowledge-scan / Phase 3 contract-audit findings.

These living docs still describe machinery removed by the plain-Git migration (#1279). Every target is a file that the unpushed branch coga/fix-stale-doc-references-left-by-the-plain-git-m-bc5100 (ticket fix-stale-doc-references-left-by-the-plain-git-mig, B1-B24) already edits, but that branch does not carry these fixes. A separate main-based PR would conflict, so land them on top of that branch or after it merges. Verified not fixed on that branch, and still stale against origin/main.

- G13 (ca-08, ks-01) src/coga/resources/templates/coga/recurring/resolve-conflicts/ticket.md l.31-46: replace the lease/generation/control/strict-publication paragraph with a pointer to coga/recurring/delegation.
- G20 (ks-01, ca-04) src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/autofix/SKILL.md l.83: delete 'temp-control scans copy it back to the durable workspace'.
- G23 (ks-01, ca-04) src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md l.87-88 and l.204: drop 'first carrier publishes ... pinned to control's absence' and 'publish the operating root's state as the CLI's exit sweep would' (runner.run_entry only reports and bumps).
- G41 (ks-11) src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md l.57: say a repo-wide validate --fix also removes orphan launch tmp areas (link coga/launch#run-state).
- G56 (ks-11) src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md l.65: 'confirmed on the base branch' -> 'once you approve the vision and the batch' (link build/onboarding).
- G43 (ks-15) docs/contexts/coga-dev/codebase/gotchas/SKILL.md l.67-69: recurring shims are edge shims running coga_edge.<mod>.main through runner.run_entry, not run_recipe registry shims; fix the test claim.
- G64 (ca-01) same file l.27: mark_active validates the prospective ticket before writing; drop 'post-write' from the TaskValidationError sentence.
- G46 (ks-16) src/coga/resources/templates/coga/bootstrap/skills/bootstrap/ticket/SKILL.md l.325-326: drop 'same shape as the bootstrap/dream skill uses' for Proposals, or point to coga/blackboard.
- G76 (ca-05) same file l.218: drop 'which also searches the pre-rename relay-os/tasks/ tree'.
- G48 (ks-17) docs/contexts/coga-dev/current-direction/SKILL.md l.27 (+ l.8 Last updated): 'Until implemented, the current topics still describe today's behavior' is false; the decision landed in #1279.
- G67 (ca-03) src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md l.38: the ## Dev example names branch:/worktree:/pr:; use the coga/git record (branch, base, remote, reviewed, pr) or defer to coga/git.

Also seen while authoring PR #1290 (comments/docstrings only, left out of that PR's scope): src/coga/compose.py ~l.403 still mentions a 'checkout notice' and a checkout parameter; recurring_state.ensure_parent_state mentions a receipt; several 'publish' comments remain in recurring.py, launch.py, repl_supervisor.py and megalaunch.py. Check each against the fix-stale branch before editing.

Evidence: .coga/dream-scans is not kept; each line names its shard. Acceptance: each claim matches code (grep per named symbol), tests/test_packaging.py passes, coga validate --json shows no new issues.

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
## Dev

pr: https://github.com/FastJVM/coga/pull/1301
branch: coga/correct-migration-claims-the-fix-stale-branch-s--6ee4ac
base: main
remote: origin
reviewed: 47cbbe25f354d42d4c383e4ccbf76f6bd08b93cb

## Implement handoff

- Reused the three commits from the earlier attempt's branch `coga/correct-migration-claims-the-fix-stale-branch-s--cf32ec`
  (79a25c5f5, d466b51e4, 7cf2fa3cf, including Codex's peer-review corrections), cherry-picked cleanly onto main 999a441c4.
  Owner resolution on that attempt (2026-11-28): base on main; no longer waits on fix-stale-doc-references-left-by-the-plain-git-mig; re-verify before publishing.
- Added dbf2d2b3f: dropped an orphan `scope: clone` comment in tests/test_recurring_shims.py.
- Re-verified against current main: all eleven G items, mark.PREPARE_ACTIVE_ERRORS and megalaunch._activate_for_launch, the
  ticket_override validation before writing in mark_active, mark_in_progress, mark_blocked and mark_paused, and the five shims
  (run_entry: blackboard-size, blocker-reminders, skill-update; run_reported: phone-home, trim-log).
  Also checked runner.RECIPES, run_recipe->run_reported, validate's orphan-tmp sweep, pr_assist.assist_session_from_env and
  task_env.TASK_ENV_KEYS, plus the anchors #section-regimes, #ticket-git-record, #run-state, bootstrap/workflows/build/onboarding.md
  and coga/recurring/delegation.
- A trial merge with fix-stale tip `e9f49b208` found conflicts in `coga-dev/codebase/gotchas`,
  `coga-dev/current-direction`, `coga/recurring/autofix` and `coga/recurring/templates`.
  It also found a conflict in `coga-dev/internals/spool-merge` already present against `origin/main`.
  Preserve both tickets' corrections when reconciling the branches. Fix-stale already removes
  the checkout-notice wording in `compose_prompt_report` and the `_publish_startup` reference
  in `_commit_auto_activate`, so those edits stay with that branch.

## PR

```yaml
title: Correct plain-Git migration claims left in docs and docstrings
author: claude
author_evidence: >-
  Claude ran implement under megalaunch and cherry-picked three commits from the earlier
  cf32ec attempt. Codex made the earlier peer-review corrections carried in 2d10745ed
  and the launch docstring correction in 47cbbe25f.
head: 47cbbe25f354d42d4c383e4ccbf76f6bd08b93cb
base: 999a441c452550f41f1ad2c17330578bfb79fbae
depth: deep
rationale: "The change spans several documented contracts. Codex authored part of the diff, and four changed files conflict with the pending fix-stale branch in a trial merge."
implementation: "Updates documentation, comments and docstrings to match the plain-Git implementation and links to the owning topics. The review also corrected launch's description of prospective activation validation."
deviations: "Based on main per the owner's 2026-11-28 resolution. The fix-stale branch retains its checkout-notice and grouped-publication docstring edits."
limitations: "The trial merge found conflicts in four files changed here and an existing conflict in the spool-merge topic. Verification used Python 3.12.12 on Linux. Native Windows and macOS verification is deferred to release."
files:
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: "G43 shim and test coverage; G64 prospective validation and dependency activation."
  docs/contexts/coga-dev/current-direction/SKILL.md: "G48 records that the plain-Git decision landed in #1279."
  src/coga/launch.py: "Local startup writes, prospective activation validation and the delegated launch callback."
  src/coga/recurring.py: "Local recurring creation, ledger snapshots and log merges."
  src/coga/recurring_state.py: "Carrier initialization by exclusive creation; no receipt."
  src/coga/repl_supervisor.py: "Assist attribution and deferred completion."
  src/coga/runner.py: "Failure reporting shared by registered recipes and edge workers."
  src/coga_edge/megalaunch.py: "Dependency resolution and activation as local ticket writes."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md: "G67 points to the coga/git record."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md: "G41 orphan tmp cleanup; G56 onboarding approval."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/autofix/SKILL.md: "G20 drops temp-control copy-back."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "G23 local carrier creation; run_entry reports and bumps."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/ticket/SKILL.md: "G46 links blackboard proposals; G76 drops relay-os search."
  src/coga/resources/templates/coga/recurring/resolve-conflicts/ticket.md: "G13 links to coga/recurring/delegation."
  tests/test_recurring_shims.py: "Comments/docstrings describe the edge shim; orphan comment removed."
review:
  reviewer: codex
  kind: self
  status: passed
  head: 47cbbe25f354d42d4c383e4ccbf76f6bd08b93cb
  base: 999a441c452550f41f1ad2c17330578bfb79fbae
  detail: >-
    Codex reviewed all 15 files against origin/main and traced the eleven findings to the
    owning code and topics. Checked the launch readiness and refusal paths, scoped task
    environment, recurring delegation and shim entry points, exclusive carrier creation,
    validation and blocker resolution. Compared Python syntax trees after removing docstrings
    and verified all six added Markdown links. Corrected the additional post-write validation
    claim in launch.py and reviewed the resulting commit. Codex authored part of the earlier
    branch and the launch correction, so the final diff has mixed authorship and this receipt
    records self-review. No unresolved findings in this diff against origin/main.
checks:
  - command: >-
      review_tmp=$(mktemp -d -p /tmp coga-peer-review.XXXXXXXX) && export TMPDIR="$review_tmp" &&
      trap '.venv/bin/python -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$review_tmp"' EXIT &&
      PYTHONPATH="$PWD/src" .venv/bin/python -m pytest -q -p no:cacheprovider -x
    status: passed
    head: 47cbbe25f354d42d4c383e4ccbf76f6bd08b93cb
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: "Pop!_OS 24.04 LTS (Linux), Python 3.12.12. 3,284 passed, 29 skipped, 0 failed in 168.60s. The disposable tmp directory was cleaned up."
  - command: >-
      review_tmp=$(mktemp -d -p /tmp coga-peer-packaging.XXXXXXXX) && export TMPDIR="$review_tmp" &&
      trap '.venv/bin/python -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$review_tmp"' EXIT &&
      PYTHONPATH="$PWD/src" .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_packaging.py
    status: passed
    head: 47cbbe25f354d42d4c383e4ccbf76f6bd08b93cb
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: "Pop!_OS 24.04 LTS (Linux), Python 3.12.12. 43 passed, 0 skipped, 0 failed in 8.73s. The disposable tmp directory was cleaned up."
  - command: PYTHONPATH="$PWD/src" .venv/bin/coga validate --json
    status: passed
    head: 47cbbe25f354d42d4c383e4ccbf76f6bd08b93cb
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: "Exit 0, zero errors and the prior 82 warnings. No issues for the changed files or this ticket."
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 47cbbe25f354d42d4c383e4ccbf76f6bd08b93cb
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: "No whitespace errors."
```
