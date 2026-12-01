---
title: Sweep orphan tmp trees that contain read-only directories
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

Launch sweeps orphaned launch tmp areas under `coga/.coga/tmp/<token>/` with plain `shutil.rmtree` (`_remove_tree` in `src/coga/run_state.py`). When a dead launch left a read-only directory behind, the sweep fails with `[Errno 13] Permission denied` on every entry inside it, then `[Errno 39] Directory not empty` up the tree. It retries on every later launch, printing about 14 warnings each time until a human runs `chmod -R u+w` and deletes the area.

Observed 2026-11-23: a launch ran pytest with `$TMPDIR` inside its tmp area. `test_installed_wheel_init_and_*` left `company/coga/bootstrap/recurring-promote/` as `dr-xr-xr-x`, which blocked the sweep on `coga launch` and `coga chat` until the area was removed by hand.

### Requirements

- `_remove_tree` handles permission failures. When a delete fails because the parent directory is not writable, make that directory (and the entry, if it is a directory) owner-writable and retry. Only report what still fails after the retry. Never follow symlinks out of the tmp area while changing permissions.
- A remaining failure produces one concise warning per orphan area, not one line per file and ancestor.
- Add a regression test: an orphan tmp area that contains a read-only subdirectory holding files is fully removed by `sweep_orphans`, and so is the same layout found by validate's `orphan-tmp` fix.
- Find why `test_installed_wheel_init_and_*` leaves read-only copies of packaged resources (wheel install permissions, or a chmod in the test), and make the test clean up or avoid creating them.
- Update the owning topic for launch tmp/run state if its contract mentions sweep failure behavior.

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

pr: https://github.com/FastJVM/coga/pull/1300
branch: coga/sweep-orphan-tmp-trees-that-contain-read-only-di-2bea31
base: main
remote: origin
reviewed: 3d3f7a581f50baaf59cb6cb0ac3441ebb31fda95

## Implement handoff

Most of the ticket had already landed on main before this step:
- c771516f2 / d5e09df4c: `_remove_tree` (`src/coga/run_state.py`) retries a
  permission failure after `_make_owner_writable` grants the owner rwx on
  directories (files keep their modes on POSIX, w on Windows) and never
  follows a symlink. Tests: `test_launch_purge_removes_read_only_trees`,
  `test_sweep_removes_read_only_orphans_without_touching_link_targets`,
  `test_purge_keeps_modes_of_hard_linked_files_outside_the_area`.
- Root cause of the leak: `test_installed_wheel_init_and_phone_home_are_isolated`
  (`tests/test_packaging.py`) chmods the installed resources read-only, and
  `shutil.copytree` of `bootstrap/recurring-promote` into the fork copied those
  directory modes. c771516f2 makes the fork's directories 0o755 after the copy.
  The test's `finally` already restores write bits on the installed resources.

This step (commit 8c0c94dad) adds what was still missing:
- `_summarize` in `run_state.py`: `sweep_orphans` reports one failure per
  orphan area ("<first failure> (and N more)") rather than one per entry and
  ancestor. The launch-purge warning uses the same summary.
- Tests: `test_unremovable_orphan_warns_once_per_area` (POSIX, non-root:
  stubs `_make_owner_writable` so the retry fails, then checks one failure per
  area from both the sweep and a launch's sweep) and
  `test_validate_fix_removes_read_only_orphans` (validate `--fix` on the
  read-only layout).
- `coga/launch` topic: an unfinished removal warns once per area, naming the
  first failure and how many more followed.

## Peer review handoff

The review found that `validate --fix` could emit a repair warning and then
rediscover the same orphan in its read-only scan. Commit `3d3f7a581` uses the
repair sweep's warnings for fix-mode reporting. The failure regression now
covers sweep, launch, and validate with two unremovable areas. The owning launch
topic covers both launch and validate warnings.

The implement step's rebase script refused because
`move-the-assembler-trial-evidence-out-of-the-shipp` had unstaged edits. The
review fetched `origin/main` and confirmed the branch is based directly on its
tip, `999a441c4`. Review left the unrelated ticket changes in place.

## PR

```yaml
title: Warn once per orphan tmp area that cleanup cannot remove
author: claude
author_evidence: >-
  Claude Code (claude-opus-5-5) authored the implementation in 8c0c94dad.
  Codex authored the review correction in 3d3f7a581.
head: 3d3f7a581f50baaf59cb6cb0ac3441ebb31fda95
base: 999a441c452550f41f1ad2c17330578bfb79fbae
depth: skim
rationale: >-
  The change is limited to cleanup diagnostics and the validate repair report.
  The full Linux suite and non-root permission tests cover the affected paths.
implementation: >-
  Launch purge and orphan sweeps report the first removal failure and a count
  of additional failures in one warning per area. In fix mode, validate uses
  the sweep's orphan diagnostics. Tests cover failed cleanup reporting and
  successful repair of a read-only orphan.
deviations: >-
  Main already contains the permission retry, link handling and wheel-test
  cleanup in c771516f2 and d5e09df4c.
limitations: >-
  The warning regression uses POSIX directory permissions and skips on Windows
  and as root. Native Windows and macOS verification is deferred to release.
files:
  src/coga/run_state.py: "Report one summarized failure per area for purge and sweep."
  src/coga/validate.py: "Honor the sweep's diagnostics in fix mode so a failed area appears once."
  tests/test_run_state.py: "Cover per-area failure warnings and successful repair of a read-only orphan."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "Document the per-area warning contract for launch and validate."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 3d3f7a581f50baaf59cb6cb0ac3441ebb31fda95
  base: 999a441c452550f41f1ad2c17330578bfb79fbae
  detail: >-
    Codex reviewed the full diff and traced launch purge, orphan sweep and
    validate in a separate session from the Claude Code implementation.
    Codex fixed the duplicate validate warning, then reviewed its own
    correction and verified the resulting head. Review confirmed the earlier
    wheel cleanup and permission retry on the base. No open findings in the diff.
checks:
  - command: 'TMPDIR=/tmp/coga-orphan-review-uywzu1_9 TERM=dumb PYTHONPATH="$PWD/src" .venv/bin/python -m pytest -q'
    status: passed
    head: 3d3f7a581f50baaf59cb6cb0ac3441ebb31fda95
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: "Pop!_OS 24.04 LTS, Python 3.12.12, non-root. 3286 passed, 29 skipped in 187.86s."
  - command: 'TMPDIR=/tmp/coga-orphan-review-py311-k58b7qcb TERM=dumb PYTHONPATH="$PWD/src" /tmp/coga-orphan-review-py311-k58b7qcb/venv/bin/python -m pytest tests/test_run_state.py -q'
    status: passed
    head: 3d3f7a581f50baaf59cb6cb0ac3441ebb31fda95
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: "Pop!_OS 24.04 LTS, Python 3.11.15, non-root. 33 passed in 0.58s."
  - command: '/home/n/Code/coga/.venv/bin/python -m coga.cli validate --fix --json'
    status: passed
    head: 3d3f7a581f50baaf59cb6cb0ac3441ebb31fda95
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12, non-root. In a disposable repo with a
      read-only tmp root and two orphan areas with leftover lock files, exit
      0 with two orphan warnings, each naming its own area.
```
