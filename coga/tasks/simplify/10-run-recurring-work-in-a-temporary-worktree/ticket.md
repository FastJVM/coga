---
title: 10 Run recurring work in a temporary worktree
status: active
owner: nicktoper
created: 2026-12-07 11:55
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

Reverses the in-place checkout from simplify/6 and simplify/7 (merged in #1333 and #1334). Owner decision 2026-12-07: running recurring work in the owner's own checkout was a mistake, because the owner must be able to keep working while recurring runs.

Every recurring entry point (`coga recurring`, `coga recurring launch <name>`, aliases such as `coga dream`, and `--all`) runs a repo's work in its own temporary linked worktree. The worktree has a detached HEAD at a fresh fetch of `<remote>/<base>` and lives in a temp directory outside the checkout. All of that repo's due jobs run there in sequence. At the end of the run, everything the jobs changed is pushed to `<remote>/<base>` and the worktree is removed; `--all` then moves to the next repo. The owner's checkout (branch, uncommitted edits, current ticket) is never read for state, never blocks a run and is never modified.

Observed 2026-12-07: `coga recurring --all ~/Code` swept 0 of 11 repos. Every configured repo was refused because its checkouts were on ticket branches or held uncommitted ticket edits. In claude/coga and fastci the dirt was the blocker-reminders job's own `last_reminded` watermark, written to another ticket's blackboard and never committed (e.g. `a6b218067` committed only `coga/log.md`), so the job blocks the next sweep.

### Acceptance criteria

- [x] Each repo run creates the worktree, runs every due job in it, pushes everything to `<remote>/<base>`, and removes the worktree, on success and on failure. A crashed run leaves nothing that the next run's `git worktree prune` cannot clean up.
- [x] The push includes every file a job wrote, including blackboards of tickets other than the run ticket (the blocker-reminders `last_reminded` watermark).
- [x] A failed push alerts and leaves resolution to a human; no retry logic. A conflict with the owner's concurrent work is a human problem: their own merge or PR fails.
- [x] `--all` keeps deduping repos by remote identity and does one worktree run per repo. The base-branch, dirty-checkout and "no usable checkout" refusals are removed.
- [x] `coga.local.toml` settings (e.g. `[upstream] checkouts`) resolve from the owner's checkout.
- [x] A job that needs another branch creates it inside the worktree.
- [x] `coga/recurring`, the recurring step scripts in `coga/git`, and `coga/architecture` (checkout policy) are updated in the same PR.
- [x] Tests: a run succeeds while the owner's checkout is dirty and on a ticket branch; the watermark reaches `origin/main`; no worktree remains after a successful or a failed run.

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

pr: https://github.com/FastJVM/coga/pull/1365
branch: coga/simplify-10-run-recurring-work-in-a-temporary-wo
base: main
remote: origin
reviewed: 7c8dde4164b0c63b3942dd24ef96a485c0627e10

## Owner decisions

A rejected push alerts with the unpushed commit range. No retry or recovery
ref. Refuse publication if HEAD is attached or outside the starting history.
A Git repository without a remote refuses. Outside Git, work runs in place.
Manual completion in the owner's checkout deletes the run locally.

## PR

```yaml
title: Run recurring work in a temporary worktree
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented the worktree change and the first review fixes.
  Codex authored the isolation corrections in 7c8dde416 during peer review.
head: 7c8dde4164b0c63b3942dd24ef96a485c0627e10
base: 0ecec7d14365b737f20593c07e7c785b22471e17
depth: deep
rationale: >-
  Every recurring entry point now runs against the fetched base and publishes the jobs' combined
  changes. Review the scope of that push and the removal of per-step recovery tickets.
implementation: >-
  Coga runs each repository's jobs in sequence in a detached linked worktree in locked launch
  scratch. The child reads the owner's local settings only for that root. The parent commits
  job changes, including other tickets and ignored Coga logs, rebases once onto the latest base,
  pushes once and removes the worktree. Fetch and push use the original checkout to resolve
  relative URLs. Recurring invocations skip session publication even on argument errors.
deviations: >-
  One rebase before the push accounts for base changes during a run. A conflict or push rejection
  alerts with the commit range for manual recovery. Git repositories without a remote refuse.
  Outside Git, jobs still run in place. The remaining Git carry helpers moved into ticket_git.
  The shared base fetch preserves FETCH_HEAD for its other callers too.
limitations: >-
  Windows and macOS testing is deferred to release. Slack delivery and live agents were not exercised.
  Repository validation finds the same five errors on idle-repo-issue at the base and this head.
files:
  docs/contexts/coga-dev/codebase/SKILL.md: "Source map: recurring_checkout now owns the worktree; git_carry and recurring_publication are gone."
  docs/contexts/coga-dev/internals/recurring-admission/SKILL.md: "Internals of the worktree hand-off and the simplified --all fan-out."
  docs/contexts/coga-dev/recurring/verify/SKILL.md: "Verification guide for the worktree model (template must be on the remote base)."
  docs/release-notes/README.md: "Index the new upgrade note."
  docs/release-notes/recurring-worktree.md: "Upgrade note: behavior change, removed recovery tickets, git_carry move."
  src/coga/cli.py: "Exclude all recurring commands and the scan recipe from session publication before parsing."
  src/coga/commands/recurring.py: "--all help no longer mentions a first usable checkout."
  src/coga/config.py: "Scope worktree detection and the local config override to the temporary Coga root."
  src/coga/format_bridge.py: "Scope migration publication to the matching recurring root and remove the sweep marker."
  src/coga/git_carry.py: "Deleted; its last consumer is ticket_git, which now holds the helpers."
  src/coga/recurring_checkout.py: "run_in_worktree (locked scratch, original-remote fetch and push, Coga-root check) and detach_from_invoker replace prepare_checkout and the carry machinery."
  src/coga/recurring_runner.py: "Scan and named launch hand off to the worktree; publisher, prepare step and --checkout-prepared removed; --all runs the first checkout."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md: "Checkout summary for recurring work."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "Document the recurring command exclusions from session publication."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Explain which checkout supplies machine-local settings in a nested sweep."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md: "Drop the deleted recurring_publication library from the helper list."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Checkout policy exception, recurring step scripts, bridge inside the worktree."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/important/SKILL.md: "Important alerts now name worktree and push failures."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md: "Same alert producers as important."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Owner of the checkout policy and publication contract."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: "Failure and exit-code rules for worktree and push failures."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Custom workflows add the recurring pair so finished runs are deleted."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/recurring_publication.py: "Deleted runner publisher and recovery-ticket retry."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/ticket_git.py: "Recurring publishers removed, recurring-only log-plan branches dropped, git_carry helpers inlined."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-enter/README.md: "Describe the reduced enter script."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-enter/run.py: "Only refuses a recorded ticket branch."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-exit/README.md: "Describe the reduced exit script."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-exit/run.py: "Only deletes a finished run; no publication."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-publish/README.md: "Deleted recovery script."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-publish/run.py: "Deleted recovery script."
  src/coga/resources/templates/coga/bootstrap/workflows/recurring/body.md: "Workflow text for the worktree model and branch-creating jobs."
  src/coga/resources/templates/coga/bootstrap/workflows/recurring/publish-state.md: "Deleted recovery workflow."
  src/coga/resources/templates/coga/recurring/dream/retro-done-ticket.md: "Retro copies machine-local config from COGA_LOCAL_CONFIG when set."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Dream copies machine-local config from COGA_LOCAL_CONFIG when set."
  src/coga/session.py: "Remove the obsolete suppression marker for cross-repository sweeps."
  tests/required_package_resources.txt: "Drop deleted package resources."
  tests/test_edge_distribution.py: "Drop deleted script library and consumers."
  tests/test_format_bridge.py: "Sweep migrations publish in the worktree push; dirty checkouts no longer refuse; no-remote refuses."
  tests/test_packaging.py: "Drop deleted resources."
  tests/test_recurring.py: "In-place seam for stubbed scans; CRLF recipe sweep asserts origin state end to end."
  tests/test_recurring_checkout.py: "--all no longer skips dirty or off-base checkouts; refusal fallthrough tests removed."
  tests/test_recurring_enter_exit.py: "Rewritten for scripts without Git work and end-to-end blocked and autofix runs reaching the base."
  tests/test_recurring_worktree.py: "Exercise owner isolation, remote publication and rejection, conflicting work, recovery, nested sweeps, argument errors and FETCH_HEAD preservation."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 7c8dde4164b0c63b3942dd24ef96a485c0627e10
  base: 0ecec7d14365b737f20593c07e7c785b22471e17
  detail: >-
    Codex reviewed the full diff against origin/main, traced CLI, recipe, migration, log, Git
    and recovery paths, reproduced isolation failures with disposable remotes and reviewed
    the corrected head. Separate from Claude's implementation session. Codex reviewed its
    own follow-up corrections in 7c8dde416. No outstanding must-fix findings.
    A script-only Dream alias created a branch and returned detached. Two jobs in duplicate
    checkouts published once via --all. Two forced sweeps of the packaged blocker-reminders job
    with Slack disabled published exactly one watermark and preserved the dirty owner checkout.
checks:
  - command: "PYTHONPATH=$PWD/src .venv/bin/python -m pytest"
    status: passed
    head: 7c8dde4164b0c63b3942dd24ef96a485c0627e10
    base: 0ecec7d14365b737f20593c07e7c785b22471e17
    detail: "Pop!_OS 24.04 LTS (Linux), Python 3.12.12, 3078 passed, 27 skipped in 282.37s, 0 failed."
  - command: 'PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --task "$COGA_TASK_SLUG" --json'
    status: passed
    head: 7c8dde4164b0c63b3942dd24ef96a485c0627e10
    base: 0ecec7d14365b737f20593c07e7c785b22471e17
    detail: "The reviewed ticket passed with no issues."
  - command: "PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json"
    status: failed
    head: 7c8dde4164b0c63b3942dd24ef96a485c0627e10
    base: 0ecec7d14365b737f20593c07e7c785b22471e17
    detail: >-
      5 errors on idle-repo-issue from obsolete skills keys and missing step instructions,
      60 warnings. Running the base package against the same checkout returned an identical issue list.
  - command: "git diff --check origin/main...HEAD"
    status: passed
    head: 7c8dde4164b0c63b3942dd24ef96a485c0627e10
    base: 0ecec7d14365b737f20593c07e7c785b22471e17
    detail: "No whitespace errors."
```

## Peer review

Owner approved both isolation fixes and re-review, and an explicit lease
on 763c06b63cbf0667cade676da5729105763833f9 after approval. Git range-diff
showed that tip was patch-identical to rebased 93e91ad6. The leased push
advanced the remote ticket branch to reviewed 7c8dde416.

On e10dd40bbd0fa2b3be85c5e78b9065e58639b29d against
0ecec7d14365b737f20593c07e7c785b22471e17, Pop!_OS 24.04 LTS, Python
3.12.12, `PYTHONPATH=$PWD/src .venv/bin/python -m pytest` passed 3069,
skipped 27, failed 0 in 236.34s. Seven new regression cases failed against
that implementation. Argument errors could publish pending owner edits or
write a recipe failure on the invoking ticket. A nested sweep could change
another checkout in place. Git discovery could leave a crash log, and
fetch could overwrite FETCH_HEAD. The leading separator and missing user
also reproduced early publication. Codex corrected these paths in 7c8dde416.

The focused command `PYTHONPATH=$PWD/src .venv/bin/python -m pytest
tests/test_recurring_worktree.py tests/test_format_bridge.py -q --tb=short`
passed 65, skipped 0, failed 0 in 33.38s before final doc edits.
On the commit, disposable remotes confirmed the Dream alias with a script
creating its own branch and returning detached, two jobs in one publication
across duplicate clones, and exactly one published watermark after two
forced runs of the bundled blocker-reminders job with Slack disabled.
Final review and Linux receipt are in the PR record above.
