---
title: Ticket exit refuses to switch over files the base already has
status: active
owner: nicktoper
created: 2027-01-01 17:22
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

Let `git/ticket-exit` return to the base when other tickets' files are already published there.

On a ticket branch, a session edits or creates other tickets and a publish (`coga sync`, or the session-end publish) puts them on the base and advances local `main`. The branch still shows them as changed. `switch_carrying` in `_scripts/git/_lib/ticket_git.py` carries only the current ticket, so Git refuses `git switch main` although `main` holds the same bytes. The step change then exits 1 and the checkout stays on the ticket branch.

Reproduce (on `319e40f0c`, in the `te` fixture of `tests/test_ticket_enter_exit.py`): on the ticket branch, edit another ticket or add a new one, run `coga sync` with the session's environment, then `coga bump`. Bump exits 1 both ways; without the sync it passes.

Fix: before `ticket-exit` switches to the base, drop Coga state files outside the current ticket when the local base holds the same bytes. Reuse the rule in megalaunch's `_leave_ticket_branch` and `_droppable` in `session-exit/sync_checkout.py` instead of writing a third copy.

Done means:

- Both cases (tracked edit, new untracked ticket) bump cleanly and end on the base with the files intact, covered by tests.
- A file that differs from the base is never dropped: an unpublished edit survives, and where Git refuses the switch today it still does.
- `coga/git/step-scripts` describes the behavior.

Out of scope: background writers, and the refusal when HEAD is on an unrelated branch.

Evidence and the owner's decision of 2027-01-01: `coga/tasks/decide-whether-to-prevent-megalaunch-strandings-fr`.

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

pr: https://github.com/FastJVM/coga/pull/1442
branch: coga/bugs-ticket-exit-refuses-to-switch-over-files-th
base: main
remote: origin
reviewed: 387ffb9d23d1963abbd7b95472476421edc86ed1

## Handoff (implement)

- Owner approved on 2027-01-01: `ticket-exit` imports the rule from `git/session-exit` (`published_state` in `sync_checkout.py`, sharing `_compare` with `_droppable`). Megalaunch's `_leave_ticket_branch` stays unchanged: it ignores file mode and refuses on any difference, so converging it would change behavior outside this ticket.
- Consequence: a repo with its own older copy of `git/session-exit` fails the exit with an import error until that copy is updated.
- `git/ticket-enter rebase` can still refuse an untracked ticket identical to the base's copy. During implementation the owner approved deleting that copy and the rebase brought it back. This remains outside the ticket.
- The installed Coga lacks this fix, so until it is updated a publish during a later step can still block that step's exit.
- With the fix switched off, the tracked-edit and new-ticket tests fail; the deletion and unpublished-edit tests pass either way.

## Peer review

- Rebased with `git/ticket-enter/run.py rebase` onto `db41f0585`. Both commits matched in `git range-diff` and the ticket and events log retained their exact bytes.
- On `72eeba5b4`, a published deletion followed by a new directory in the same spot lost its unpublished contents. The snapshot treats the directory as an absent file. `2e504ee1c` clears only entries present on the base and leaves deletions to Git. The regression now sees the original draft and Git's refusal.
- In the reverse case, restoring a HEAD tree put a published replacement file inside its old directory after a refused switch. `387ffb9d2` restores only tracked blobs from HEAD. Both tracked and untracked conflict tests failed before this correction and passed afterward.
- Scratch Git checks also passed for a successful directory-to-file switch, dangling link, ignored events.log, executable mode, mode mismatch and fully or partly staged state. The early suite overlapped edits. Only the fresh final-head run counts for review.

## PR

```yaml
title: Let ticket-exit return to the base over Coga state it already holds
author: claude
author_evidence: >-
  Claude Code implemented the change and recorded the handoff. Codex contributed two corrections during peer review.
head: 387ffb9d23d1963abbd7b95472476421edc86ed1
base: db41f0585d5690d42c838f0f537fb1354553d3e9
depth: deep
rationale: >-
  Review the file selection and rollback paths because ticket exit temporarily removes working files.
  The regressions cover both directions of file and directory replacement.
implementation: >-
  Ticket exit shares the session publisher's Git content and mode comparison.
  It backs up and clears matching unstaged files outside the carried set, restores them on failure,
  and leaves deletions to Git. The live ticket and pending logs still cross the switch.
deviations: >-
  The owner approved keeping megalaunch unchanged because it ignores mode and refuses any differing state.
limitations: >-
  Local copies of git/session-exit must provide published_state and git/_lib must accept the published argument.
  Ticket-enter rebase may still refuse identical untracked files. Native Windows and macOS checks are deferred to release.
files:
  docs/contexts/coga-dev/microkernel/SKILL.md: "Document the dependency on the session publisher."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md: "Explain which files are cleared and how refusal protects unpublished work."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/ticket_git.py: "Back up published files and restore them at their original paths on failure."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/sync_checkout.py: "Share the comparison with sync and select only existing local base entries for ticket exit."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/README.md: "Describe the switch and its dependency."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/run.py: "Pass published state to the return switch when the local base exists."
  tests/test_edge_distribution.py: "Check the permitted session publisher imports and the local-first resolver."
  tests/test_ticket_enter_exit.py: "Cover published edits, additions, deletions, unpublished conflicts and file or directory replacements."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 387ffb9d23d1963abbd7b95472476421edc86ed1
  base: db41f0585d5690d42c838f0f537fb1354553d3e9
  detail: >-
    Codex reviewed the full rebased diff against origin/main, traced ticket exit and sync, and reproduced both failure paths in Git.
    No overlap with the Claude implementation session. Codex wrote and self-reviewed the corrections for unpublished directory contents
    and replacement files restored to the wrong path. No outstanding findings.
checks:
  - command: |-
      export PYTHONPATH=$PWD/src TERM=dumb
      .venv/bin/python -m pytest -q -p no:cacheprovider --collect-only > "$TMPDIR/review.collected"
      d=$(mktemp -d "$TMPDIR/review.XXXX")
      grep '^tests/' "$TMPDIR/review.collected" > "$d/all"
      split -l 90 -d -a 3 "$d/all" "$d/s."
      for i in 036 011 020 033 032 027 016 023 019 037 017 034 003 004 022 002 026 025 035 018 010 000 038 001 029 015 021 030 024 031 009 014 040 013 039 012 005 008 007 006 028 041; do echo "$d/s.$i"; done |
        xargs -n1 -P8 bash -c 'mkdir "$1.tmp"; TMPDIR="$1.tmp" .venv/bin/python -m pytest -q -p no:cacheprovider @"$1" > "$1.log" 2>&1; echo $? > "$1.rc"; tail -1 "$1.log"' _
      test "$(grep -lx 0 "$d"/s.*.rc | wc -l)" -eq 42
    status: passed
    head: 387ffb9d23d1963abbd7b95472476421edc86ed1
    base: db41f0585d5690d42c838f0f537fb1354553d3e9
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.12.12. Full suite in 42 shards of up to 90 tests with eight workers.
      The review run scheduled longer shards first from prior timings. 3,677 passed, 27 skipped, 0 failed in 255s.
  - command: >-
      PYTHONPATH=$PWD/src TERM=dumb "$TMPDIR/review311/bin/python" -m pytest -q -p no:cacheprovider tests/test_ticket_enter_exit.py tests/test_session_exit.py tests/test_edge_distribution.py -k 'exit_preserves or exit_drops or exit_keeps or sync_drops or mode_and_symlink or disabled_filemode or packaged_code_imports'
    status: passed
    head: 387ffb9d23d1963abbd7b95472476421edc86ed1
    base: db41f0585d5690d42c838f0f537fb1354553d3e9
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.11.15 with the locked test dependencies in a scratch venv.
      31 passed, 0 skipped, 0 failed, 216 deselected in 46.48s.
  - command: "PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m coga.cli validate --json"
    status: passed
    head: 387ffb9d23d1963abbd7b95472476421edc86ed1
    base: db41f0585d5690d42c838f0f537fb1354553d3e9
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.12.12. No errors and three unrelated empty-description warnings."
  - command: "git diff --check origin/main...HEAD"
    status: passed
    head: 387ffb9d23d1963abbd7b95472476421edc86ed1
    base: db41f0585d5690d42c838f0f537fb1354553d3e9
    detail: "No whitespace errors."
```
