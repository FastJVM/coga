---
title: Record the Python 3.11 artifact symlink test failure as a known suite failure
  and fix it
status: done
owner: nicktoper
created: 2026-11-30 09:56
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
agent: claude
---

## Description

Filed by Dream recurring/dream 2026-W49 (run 20261130T173331Z), Phase 2 knowledge scan shard ks-17, finding F44 (class gap). Owner search found no open ticket.

tests/test_config.py::test_layout_context_artifact_symlink_rejected fails on Python 3.11.15 (Linux) on main-based bases and passes on 3.12. At least five in-flight tickets reproduced it on their recorded base to prove it unrelated, per their ## PR check receipts: stop-the-shipped-bootstrap-import-skill-presenting, decide-whether-coga-retire-runs-retro-on-canceled, report-an-unknown-or-directory-workflow-name-witho, correct-three-stale-doc-claims-that-pr-1279-also-e, and restore-coga-init-contracts-and-a-delete-topic-tha.

docs/contexts/coga-dev/testing/SKILL.md has a "Known suite failures" section ("rule these out before blaming the change under test") that does not list it. The Python 3.11 floor rule needs a green 3.11 run per release, so this also blocks release tagging. It is probably the interpreter-dependent symlink difference that the Symlink-loop rejection rule describes. Add a Known suite failures entry now. Then fix the test or the config check so it passes on 3.11.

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

pr: https://github.com/FastJVM/coga/pull/1314
branch: coga/record-the-python-3-11-artifact-symlink-test-fai
base: main
remote: origin
reviewed: a069131f6833142431a385332ca871e9dc6e267a

## Review handoff

- Codex reproduced `DID NOT RAISE ConfigError` in 0.53s with Python 3.11.15
  on archived base `5c8a1231ecd2798e9230bb843b67e28cf030d69b`, running
  `python -m pytest -q -p no:cacheprovider tests/test_config.py::test_layout_context_artifact_symlink_rejected`
  with the archived `src` on `PYTHONPATH`. The literal-name selector's
  `exists()` check misses dangling symlinks before admission can reject them.
- The review found that comparing names as exact strings would miss entries
  accessible as `SKILL.md` on a case-insensitive filesystem. Codex committed
  the `lstat()` lookup and the filesystem-casing regression test, and reviewed
  the complete resulting diff against the recorded merge base.
- `origin/main` advanced to `1cbae3a5c608739bf9684771cf4b92e282122ab4`
  through this ticket's state publication. The advance touches only this
  ticket and `coga/log.md`. The effective code base is identical, so the
  branch retains its published implementation commit and can push by
  fast-forward. An unrelated recurring ticket has local edits.

## PR

```yaml
title: List dangling SKILL.md links in context admission on Python 3.11
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented 465977024f8109643e3d99b73aa767a1b7903e02
  under coga launch. Codex authored the follow-up correction during peer review.
head: a069131f6833142431a385332ca871e9dc6e267a
base: 5c8a1231ecd2798e9230bb843b67e28cf030d69b
depth: skim
rationale: >-
  Config admission uses the filesystem's spelling rules while checking
  for dangling links. The targeted failure was reproduced on the base,
  and the full suite passed on both Python 3.11 and 3.12 at the reviewed head.
implementation: >-
  Walk the configured contexts directory without following directory symlinks.
  Use lstat on SKILL.md in each directory and pass entries to the existing
  admission check. Add a case-variant regression test and document the
  Python 3.11 failure on older bases.
deviations: >-
  The known-failure entry applies to bases that predate the fix.
limitations: >-
  Native Windows and macOS verification is deferred to release. Linux
  exercised the case-sensitive branch of the filesystem-casing test.
files:
  src/coga/config.py: >-
    Find dangling SKILL.md links on Python 3.11 using filesystem lookup.
  tests/test_config.py: >-
    Check admission for a case-variant artifact on the current filesystem.
  docs/contexts/coga-dev/testing/SKILL.md: >-
    Document the admission lookup and the historical Python 3.11 failure.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: a069131f6833142431a385332ca871e9dc6e267a
  base: 5c8a1231ecd2798e9230bb843b67e28cf030d69b
  detail: >-
    Codex had no overlap with Claude's implementation session. Codex reviewed
    the full diff, traced load_config and context resolution, reproduced the
    base failure, and authored and reviewed the filesystem-casing correction.
    The completed review found no unresolved issues.
checks:
  - command: 'TMPDIR="$review_tmp" PYTHONPATH="$PWD/src" .venv/peer-review.wT1qVC/venv/bin/python -m pytest -q -p no:cacheprovider'
    status: passed
    head: a069131f6833142431a385332ca871e9dc6e267a
    base: 5c8a1231ecd2798e9230bb843b67e28cf030d69b
    detail: >-
      Pop!_OS 24.04 LTS x86_64, Python 3.11.15. 3304 passed, 29 skipped
      in 225.72s. TMPDIR was a dedicated disposable directory under /tmp.
  - command: 'TMPDIR="$review_tmp" PYTHONPATH="$PWD/src" .venv/bin/python -m pytest -q -p no:cacheprovider'
    status: passed
    head: a069131f6833142431a385332ca871e9dc6e267a
    base: 5c8a1231ecd2798e9230bb843b67e28cf030d69b
    detail: >-
      Pop!_OS 24.04 LTS x86_64, Python 3.12.12. 3304 passed, 29 skipped
      in 230.15s. TMPDIR was a dedicated disposable directory under /tmp.
  - command: 'PYTHONPATH="$PWD/src" .venv/bin/python -m coga.cli validate --json'
    status: passed
    head: a069131f6833142431a385332ca871e9dc6e267a
    base: 5c8a1231ecd2798e9230bb843b67e28cf030d69b
    detail: >-
      Pop!_OS 24.04 LTS x86_64, Python 3.12.12. No errors and 80 warnings.
  - command: 'git diff --check origin/main...HEAD'
    status: passed
    head: a069131f6833142431a385332ca871e9dc6e267a
    base: 5c8a1231ecd2798e9230bb843b67e28cf030d69b
    detail: >-
      No whitespace errors in the complete reviewed diff.
```
