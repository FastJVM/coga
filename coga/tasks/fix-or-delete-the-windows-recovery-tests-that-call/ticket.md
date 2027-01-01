---
title: Fix or delete the Windows recovery tests that call removed code
status: active
owner: nicktoper
created: 2026-12-29 17:17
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
    assignee: owner
step: 4 (review)
---

## Description

Filed by Dream run recurring/dream, period 2026-W53, from Phase 4 (Retro) and knowledge-scan shard ks-10. Target: `tests/test_windows_process_recovery.py`.

All three tests call recurring-runner helpers that no longer exist (`_CONTROL_WORKTREE_PREFIX`, `_write_control_worktree_owner`, `_stale_owned_control_worktree`, `_cleanup_control_worktree`, `_start_repo_recurring_process`), and one passes `control_worktree` arguments that `_run_repo_recurring` in `src/coga/recurring_runner.py` no longer accepts. The fixture also writes the deleted `.coga/recurring-runs/`. The module is skipped off Windows, so Linux runs stay green, but the release-only native Windows run should fail with `AttributeError`. This was found by reading the code; nobody has run it on Windows.

Delete the module, or rewrite what is still wanted against `oscompat.ProcessTree` alone (the tree survives inspection; supervisor death kills grandchildren). First check what `tests/test_oscompat.py` already covers. In the same change, update the entry PR 1429 adds to `docs/contexts/coga-dev/testing/known-failures/SKILL.md`, and make sure the sentence in `docs/contexts/coga-dev/testing/SKILL.md` about native locks and Job Object recovery points to tests that exist.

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

pr: https://github.com/FastJVM/coga/pull/1439
branch: coga/fix-or-delete-the-windows-recovery-tests-that-ca
base: main
remote: origin
reviewed: 1d534e21841f25a227e559f39a4e29ef487b5fe7

## Implement handoff

- Deleted the module rather than porting it: the checkout-cleanup behavior it
  asserted is gone. Two `ProcessTree` contracts had no real-process coverage in
  `tests/test_oscompat.py`, so they moved there: probing by persisted identity
  leaves the tree alive (all platforms), and supervisor death stops a
  grandchild (Windows only; a POSIX process group outlives its supervisor).
- The interrupt test was dropped: it covered removed runner code, and
  `test_process_tree_stops_a_grandchild` already covers stopping the tree.
- Removed the known-failures entry, since the module no longer exists.

## Peer review

- Codex found a possible false positive in the supervisor-death test. Killing a Windows
  venv launcher can terminate the descendants independently of Coga's job
  (see `oscompat._wrapper_python` and a591c6df2). Correction 1d534e218 uses
  the base interpreter with this checkout's source path and checks its PID.
- The packaged rebase preserved both patches (`git range-diff`). Pushed with
  an explicit lease on 23b25f7c0. The diff contains only tests and testing docs.
- On Pop!_OS 24.04, Python 3.11.15, a negative control using the embedded
  supervisor script confirmed the PID and both live probes. The POSIX group
  survived supervisor death as expected and was killed and reaped separately.
  This does not exercise Windows kill-on-close.

## PR

```yaml
title: Replace dead Windows recovery tests with ProcessTree coverage
author: claude
author_evidence: >-
  The implement session log identifies Claude Opus 5.6. Codex made the
  supervisor launch correction in 1d534e218 during peer review.
head: 1d534e21841f25a227e559f39a4e29ef487b5fe7
base: aab87cfedbbd7aebfb563b61bf29ae52a8d8f5cc
depth: skim
rationale: >-
  Only tests and testing guidance changed. The full Linux suite covers the
  identity probe. Windows kill-on-close still needs a native release run.
implementation: >-
  Deletes the module whose three tests called removed recurring-runner
  helpers. Adds two tests to tests/test_oscompat.py: probing a process tree by
  persisted identity leaves it running, and killing the supervisor stops a
  grandchild on Windows. Removes the known-failures entry and points the
  testing topic at the tests that exist.
deviations: >-
  None.
limitations: >-
  Native Windows and macOS verification is deferred to release.
  test_windows_supervisor_death_stops_a_grandchild is skipped on Linux because
  only a Windows Job Object dies with its supervisor.
files:
  docs/contexts/coga-dev/testing/SKILL.md: >-
    Names the file and test that own native lock and Job Object coverage.
  docs/contexts/coga-dev/testing/known-failures/SKILL.md: >-
    Drops the entry for the deleted module.
  tests/test_oscompat.py: >-
    Adds the identity-probe and supervisor-death tests.
  tests/test_windows_process_recovery.py: >-
    Deleted; it tested removed recurring-runner code.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 1d534e21841f25a227e559f39a4e29ef487b5fe7
  base: aab87cfedbbd7aebfb563b61bf29ae52a8d8f5cc
  detail: >-
    Codex reviewed the full rebased diff against ProcessTree, the Windows
    job wrapper and the current recurring runner. No overlap with Claude's
    implementation session. Codex wrote and self-reviewed the correction
    that bypasses the venv launcher and verifies the supervisor PID so an
    outer job cannot mask a leak. No unresolved findings.
checks:
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: passed
    head: 1d534e21841f25a227e559f39a4e29ef487b5fe7
    base: aab87cfedbbd7aebfb563b61bf29ae52a8d8f5cc
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12. 3672 passed, 25 skipped,
      0 failed in 341.08s.
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json
    status: passed
    head: 1d534e21841f25a227e559f39a4e29ef487b5fe7
    base: aab87cfedbbd7aebfb563b61bf29ae52a8d8f5cc
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12. 61 OK, no errors, one existing
      empty-description warning on add-a-default-agent-in-toml.
  - command: PYTHONPATH=$PWD/src python3.11 -
    status: passed
    head: 1d534e21841f25a227e559f39a4e29ef487b5fe7
    base: aab87cfedbbd7aebfb563b61bf29ae52a8d8f5cc
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.11.15. One manual negative control passed
      in 0.049s. The inline harness extracted the supervisor script from the
      test, verified the PID and live probes, killed the supervisor and
      confirmed the POSIX group survived before killing and reaping it.
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 1d534e21841f25a227e559f39a4e29ef487b5fe7
    base: aab87cfedbbd7aebfb563b61bf29ae52a8d8f5cc
    detail: >-
      No whitespace errors in the four changed files.
  - command: python -m pytest (native Windows and macOS)
    status: not-run
    detail: >-
      Native checks are release-only under coga-dev/testing/verification.
```
