---
title: Retire the hidden .coga state directory
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga/architecture
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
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
step: 2 (peer-review)
agent: claude
---

## Description

Remove coga/.coga/ as a state location. Durable state belongs in tracked files; disposable scratch belongs in the launch work dir outside the checkout. Delete the retired areas and their legacy code paths, and give each remaining live user a new home or remove it.

## Context

### Current users of `.coga/` (audited 2026-12-04)

- `data/`, `tmp/` — retired launch scratch. Only `run_state.legacy_state`
  (inventory, reported by `coga validate`) and `run_state.legacy_exit_marker`
  (upgrade-time `step-exit-failed` gate read by `step_scripts.py:199`) still
  touch them. Remove both code paths and the validate report.
- `dream-scans/` — no writer left. Remove any doc mention.
- `recurring-runs/<ts>.md` and `recurring-clone/` — removed by
  `simplify/1-simplify-recurring-around-copied-run-tickets` (run outcomes move to
  `coga/log.md`, autofix becomes a recurring job, clone scope is dropped).
- `megalaunch-selection.json` — `coga_edge/megalaunch.py` `_selection_path`,
  replayed by `megalaunch --relaunch`. **Decided: drop `--relaunch`.** `pick`
  stays but no longer saves its selection. A repeatable batch is a tasks
  subdirectory (`coga megalaunch <dir>`, numeric prefixes for order), which
  is tracked and visible. Remove the flag, `save_selection` /
  `_selection_path`, and update `coga/megalaunch` and `--help` text.

### Also update

- `commands/update.py` host `.gitignore` block (`.coga/` line and comment),
  `coga/.gitignore`.
- Docs that name `.coga/`: `coga/architecture` (keep work visible), launch
  run-state, recurring docs, codebase/gotchas, release notes for the removal.
- Tests that assert on `.coga/` paths.

### Constraints

- Sequence after (or together with) the recurring redesign for the two
  recurring users; the legacy-area removal and `dream-scans` cleanup can
  land first.
- Do not delete operator data on upgrade without a release note; existing
  `.coga/` directories may hold unique work (e.g. `rebase-saved/` backups).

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

branch: coga/simplify-3-retire-the-hidden-coga-state-director
base: main
remote: origin


## Origin

From a `coga chat` session with the owner (2026-12-04). Owner direction:
`.coga/` is not needed. Owner decided to drop megalaunch `--relaunch`. Recurring users are
handled by `simplify/1-simplify-recurring-around-copied-run-tickets`.


## Implement (2026-12-04)

Scope landed on this branch (simplify/1 and /2 branches had no commits yet):

- Legacy areas: removed `run_state.legacy_state` / `legacy_exit_marker` /
  `_legacy_primary_root`, the `step_scripts.exit_failure` legacy-marker read,
  validate's `legacy-state` report and its `validate_drift` classification;
  dropped the matching paragraphs in `coga/launch` and `coga/workflows`.
- Megalaunch: removed `--relaunch`, `save_selection`, `load_selection`,
  `_selection_path`, `_saved_selection_still_on_disk`; `--pick` help and
  `coga/megalaunch` now point at `coga megalaunch <dir>` for repeatable batches.
- dream-scans: the audit said "no writer left", but the Dream ticket and
  `scan-protocol` still told agents to `mkdir .coga/dream-scans/...`. New home:
  `$TMPDIR/dream-scans/<phase>/` (launch scratch, locked for the launch, so the
  old "reaped mid-run" concern behind "never $TMPDIR" no longer applies). A
  `partial` phase now merges what landed and records unread paths on the
  blackboard instead of keeping the dir for days.
- Gitignore: **kept** the `.coga/` line (host block in `update.py`, template,
  repo `.gitignore`, `coga/.gitignore`) with a "retired; may hold unique work"
  comment. Reasons: recurring still writes `recurring-runs/` and
  `recurring-clone/` until simplify/1 lands, and un-ignoring leftovers (e.g.
  `rebase-saved/`) would let `git add -A` commit operator data.
- Release note: `docs/release-notes/retired-coga-state.md`.

Left for others (remaining `.coga` users):

- `recurring-runs/`, `recurring-clone/`, autofix-analyze, and their docs/tests
  belong to `simplify/1-simplify-recurring-around-copied-run-tickets`. After it
  lands, consider dropping the `.coga/` ignore line in a later release.
- `<git root>/.coga/clean-install/` (dev-repo clean-install evidence in
  `scripts/clean-install/*` and the `coga/testing/clean-install` skills) is the
  git-root `.coga`, not `coga/.coga/`, and was not in the audit. Left untouched.
- `src/coga_edge/megalaunch.py` moves under simplify/2; expect a small rebase
  conflict there.

## PR

```yaml
title: Retire the hidden coga/.coga state directory
author: claude
author_evidence: Implement session ran on Claude (Opus 5.5) under coga launch.
head: 188200223d2ecc9ef967a6c314128ad0908d7d27
base: eed1094b5ebe4b2e4955b7d7b47e772e449814f6
depth: deep
rationale: >-
  Removes a CLI flag (megalaunch --relaunch), a launch gate (legacy
  step-exit-failed markers), and changes Dream's scan-directory contract
  that agents follow. Behavior and operator-data guarantees deserve a diff read.
implementation: >-
  Deletes the legacy .coga/data and .coga/tmp inventory and marker read, the
  validate legacy-state report and its drift classification; removes
  --relaunch and the saved picker selection; moves Dream scan files to
  $TMPDIR/dream-scans/<phase>/ with partial results recorded on the
  blackboard; rewrites the .coga/ gitignore comments; adds a release note.
deviations: >-
  Keeps the .coga/ ignore line rather than deleting it, because recurring
  still writes there until simplify/1 lands and leftovers may hold unique
  work. The audit called dream-scans writer-less, but the Dream ticket and
  scan-protocol still wrote it, so it got a new home rather than a doc-only edit.
limitations: >-
  Recurring users (.coga/recurring-runs, .coga/recurring-clone) remain and
  belong to simplify/1. The git-root .coga/clean-install/ dev evidence is
  untouched (outside coga/.coga/ and not in the audit). megalaunch.py moves
  under simplify/2, so expect a rebase conflict there.
files:
  .gitignore: Repo host block comment for retired .coga/.
  coga/.gitignore: Live managed block comment for retired .coga/.
  docs/contexts/coga-dev/packaging/SKILL.md: Drop run-record/selection description of .coga/.
  docs/release-notes/retired-coga-state.md: Release note for the removal and operator-data guidance.
  src/coga/commands/update.py: Host gitignore block comment and docstring.
  src/coga/resources/templates/coga/.gitignore: Packaged gitignore comment for retired .coga/.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: Drop legacy-state validation paragraph.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: Drop --relaunch; point at directory batches.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: Drop pre-upgrade step-exit-failed marker contract.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/scan-protocol/SKILL.md: Scan directory moves to launch scratch; partial recorded on blackboard.
  src/coga/resources/templates/coga/recurring/dream/ticket.md: Same scan-directory move in Dream's procedure; orphan-tmp wording.
  src/coga/run_state.py: Remove legacy_state, legacy_exit_marker and helpers.
  src/coga/step_scripts.py: exit_failure no longer reads legacy markers.
  src/coga/validate.py: Remove legacy-state report.
  src/coga_edge/megalaunch.py: Remove --relaunch and selection save/load.
  src/coga_edge/validate_drift.py: Remove legacy-state classification; comment fix.
  tests/test_dream_worker_templates.py: Assert the new scan-directory contract.
  tests/test_megalaunch.py: Drop selection tests; assert --relaunch is gone and nothing is saved.
  tests/test_recurring_enter_exit.py: Drop legacy-marker rerun test.
  tests/test_run_state.py: Assert retired areas are ignored, not reported or removed.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Independent review is the next workflow step (peer-review).
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 188200223d2ecc9ef967a6c314128ad0908d7d27
    base: eed1094b5ebe4b2e4955b7d7b47e772e449814f6
    detail: 3203 passed, 29 skipped in 362s (Linux).
  - command: .venv/bin/coga megalaunch --help
    status: passed
    head: 188200223d2ecc9ef967a6c314128ad0908d7d27
    base: eed1094b5ebe4b2e4955b7d7b47e772e449814f6
    detail: Help renders; --relaunch absent; --pick text points at directory batches.
```
