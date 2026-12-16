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
step: 2 (peer-review)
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

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/simplify-10-run-recurring-work-in-a-temporary-wo
base: main
remote: origin

## Plan (owner-approved 2026-12-15, attended session)

- New core `coga.recurring_worktree`: owner checkout → prune, fetch
  `<remote>/<base>`, `git worktree add --detach` in a temp dir, child process in
  the worktree (`COGA_LOCAL_CONFIG` = owner's `coga.local.toml`), then
  `git add -A`, commit, push `HEAD:refs/heads/<base>`, `worktree remove --force`.
- Parent and child session exits suppressed; the final push carries the session log.
- Per-step publication removed: `git/recurring-exit` only deletes a done run;
  `git/recurring-enter` keeps its name, drops base checks. Runner publisher,
  `recurring/publish-state` recovery workflow and `git/recurring-publish` deleted.
- Owner's choices: failed push → alert naming unpushed commit SHA (no ref, no
  retry); HEAD left attached/not descending from start → nothing pushed, alert;
  Git repo without remote → refuse; outside Git → run in place (unchanged);
  manual resume of an open run in own checkout → exit deletes locally, human commits.

## PR

```yaml
title: Run recurring work in a temporary worktree
author: claude
author_evidence: >-
  Attended implement session on Claude Opus 5.5 (claude-opus-5-5) with the owner present; plan approved in session.
head: 763c06b63cbf0667cade676da5729105763833f9
base: 377a6e30eac4818925146e8598bc914e5228e792
depth: deep
rationale: >-
  Reverses simplify/6-7 and changes where every recurring job runs and how its state reaches the base;
  deletes per-step publication and the recovery ticket. Significant behavior change; inspect the diff.
implementation: >-
  recurring_checkout.run_in_worktree fetches <remote>/<base>, adds a detached worktree in a temp dir, re-runs
  the same coga command there (COGA_RECURRING_WORKTREE=1, COGA_LOCAL_CONFIG=owner coga.local.toml), then
  git add -A (plus force-added ignored logs), commits, rebases once onto a refetched base, pushes, and removes
  the worktree in finally. Parent and child session exits are suppressed. git/recurring-exit only deletes a done run.
deviations: >-
  Adds a single rebase onto the refetched base before the push (not in the ticket text): Retro direct deletes,
  the owner's session publishes and PR merges move the base mid-run, so a plain push would almost always fail.
  coga.git_carry folded into ticket_git (microkernel: one consumer left). The format bridge inside the worktree
  skips its own checks and commit. A Git repo without a remote now refuses recurring work.
limitations: >-
  A SIGKILLed run leaves its temp directory until the OS cleans it; git worktree prune clears the metadata only
  after the directory is gone (not tested). Windows/macOS not run (release-only tier).
files:
  docs/contexts/coga-dev/codebase/SKILL.md: "Source map: recurring_checkout now owns the worktree; git_carry and recurring_publication are gone."
  docs/contexts/coga-dev/internals/recurring-admission/SKILL.md: "Internals of the worktree hand-off and the simplified --all fan-out."
  docs/release-notes/README.md: "Index the new upgrade note."
  docs/release-notes/recurring-worktree.md: "Upgrade note: behavior change, removed recovery tickets, git_carry move."
  src/coga/commands/recurring.py: "--all help no longer mentions a first usable checkout."
  src/coga/format_bridge.py: "Inside the recurring worktree the bridge migrates in place and the worktree push publishes it."
  src/coga/git_carry.py: "Deleted; its last consumer is ticket_git, which now holds the helpers."
  src/coga/recurring_checkout.py: "run_in_worktree and its final commit, rebase and push replace prepare_checkout and the carry machinery."
  src/coga/recurring_runner.py: "Scan and named launch hand off to the worktree; publisher, prepare step and --checkout-prepared removed; --all runs the first checkout."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md: "Checkout summary for recurring work."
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
  src/coga/session.py: "suppress_session_exit takes a reason so recurring skips report why."
  tests/required_package_resources.txt: "Drop deleted package resources."
  tests/test_edge_distribution.py: "Drop deleted script library and consumers."
  tests/test_format_bridge.py: "Sweep migrations publish in the worktree push; dirty checkouts no longer refuse; no-remote refuses."
  tests/test_packaging.py: "Drop deleted resources."
  tests/test_recurring.py: "In-place seam for stubbed scans; CRLF recipe sweep asserts origin state end to end."
  tests/test_recurring_checkout.py: "--all no longer skips dirty or off-base checkouts; refusal fallthrough tests removed."
  tests/test_recurring_enter_exit.py: "Rewritten for scripts without Git work and end-to-end blocked and autofix runs reaching the base."
  tests/test_recurring_worktree.py: "Acceptance tests: dirty ticket-branch owner, watermark on origin, worktree removed on success and failure, moved base, conflict, branch left, no remote."
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Peer review is the next workflow step (other-agent).
checks:
  - command: python -m pytest
    status: passed
    head: 763c06b63cbf0667cade676da5729105763833f9
    base: 377a6e30eac4818925146e8598bc914e5228e792
    detail: 3062 passed, 27 skipped (Linux, .venv editable install); working tree identical to head at run time.
  - command: coga validate --json
    status: passed
    head: 763c06b63cbf0667cade676da5729105763833f9
    base: 377a6e30eac4818925146e8598bc914e5228e792
    detail: Same 5 errors as the base, all pre-existing in the unrelated idle-repo-issue ticket.
```

## Handoff (implement → peer-review)

- Implemented per the owner-approved plan above; see `## PR` deviations for the
  added rebase-before-push, the git_carry fold and the bridge-in-worktree mode.
- Test seam: `COGA_RECURRING_WORKTREE=1` runs a scan in place (as the worktree
  child does), used by tests that stub launches in-process.
- Not done: crash (SIGKILL) cleanup is only covered by `git worktree prune` at
  the next run's start; no test.
