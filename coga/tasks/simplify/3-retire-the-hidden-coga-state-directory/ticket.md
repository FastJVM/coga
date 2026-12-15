---
title: Retire the hidden .coga state directory
status: done
owner: nicktoper
created: 2026-12-04 12:06
contexts:
- coga-dev/principles
- coga/architecture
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

pr: https://github.com/FastJVM/coga/pull/1331
branch: coga/simplify-3-retire-the-hidden-coga-state-director
base: main
remote: origin
reviewed: 82610f1f4d7a35633ae1fc6c93a77832dda1b8e7


## Origin

From a `coga chat` session with the owner (2026-12-04). Owner direction:
`.coga/` is not needed. Owner decided to drop megalaunch `--relaunch`. Recurring users are
handled by `simplify/1-simplify-recurring-around-copied-run-tickets`.


## Handoff

The recurring redesign owns the remaining run records and clone ledger. The managed ignore rule protects these files and older backups. The release note documents which paths an operator can retire. The separate clean-install harness writes its evidence at the Git root.

Claude implemented the change. Codex independently reviewed it and committed the review corrections. The reconciliation retained the already-published implementation commit as an ancestor so the ticket branch can fast-forward on handoff.

## PR

```yaml
title: Retire legacy launch state and saved megalaunch selections
author: claude
author_evidence: "Claude (Opus 5.5) ran the implementation session. Codex contributed corrections during peer review."
head: 82610f1f4d7a35633ae1fc6c93a77832dda1b8e7
base: 82be61fb535092d8c705b45c0596c107b5fca889
depth: deep
rationale: "Review the removal of the legacy failed-exit gate and the picker replay option before upgrading."
implementation: "Removes the legacy state inventory, marker lookup, and picker persistence. Dream merges completed and partial scan findings into its blackboard before launch scratch expires."
deviations: "The Dream prompt still directed agents to create hidden scan files, so its scan protocol now uses launch scratch. The ignore rule remains to protect operator backups and live recurring state."
limitations: "The recurring-runs and recurring-clone directories remain until simplify/1-simplify-recurring-around-copied-run-tickets lands. Native macOS and Windows suite runs are deferred to release."
files:
  .gitignore: "Keep backups and current recurring files ignored in this repository."
  AGENTS.md: "Remove the obsolete saved picker selection from the local-state inventory."
  coga/.gitignore: "Align the live managed block with the packaged ignore rule."
  docs/contexts/coga-dev/packaging/SKILL.md: "Drop run-record/selection description of .coga/."
  docs/release-notes/retired-coga-state.md: "Release note for the removal and operator-data guidance."
  src/coga/commands/update.py: "Host gitignore block comment and docstring."
  src/coga/resources/templates/coga/.gitignore: "Explain the retained ignore rule in new Coga workspaces."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "Drop legacy-state validation paragraph."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Drop --relaunch; point at directory batches."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Drop pre-upgrade step-exit-failed marker contract."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/scan-protocol/SKILL.md: "Scan directory moves to launch scratch; partial recorded on blackboard."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/SKILL.md: "Identify the launch work directory as the orphan cleanup location."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Same scan-directory move in Dream's procedure; orphan-tmp wording."
  src/coga/run_state.py: "Remove legacy_state, legacy_exit_marker and helpers."
  src/coga/step_scripts.py: "exit_failure no longer reads legacy markers."
  src/coga/validate.py: "Remove legacy-state report."
  src/coga_edge/megalaunch.py: "Remove --relaunch and selection save/load."
  src/coga_edge/validate_drift.py: "Remove legacy-state classification; comment fix."
  tests/test_dream_worker_templates.py: "Assert the new scan-directory contract."
  tests/test_megalaunch.py: "Drop selection tests; assert --relaunch is gone and nothing is saved."
  tests/test_recurring_enter_exit.py: "Drop legacy-marker rerun test."
  tests/test_run_state.py: "Exercise the upgrade case with a legacy exit marker and an orphan in launch scratch."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 82610f1f4d7a35633ae1fc6c93a77832dda1b8e7
  base: 82be61fb535092d8c705b45c0596c107b5fca889
  detail: "Codex reviewed all changed files against origin/main, traced validate, launch, and picker entry points, audited remaining .coga users, and verified the final tree. No participation in the Claude implementation session. Codex corrected upgrade and cleanup instructions and added a legacy-marker regression assertion during review. No outstanding findings in this change."
checks:
  - command: "TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider"
    status: passed
    head: 82610f1f4d7a35633ae1fc6c93a77832dda1b8e7
    base: 82be61fb535092d8c705b45c0596c107b5fca889
    detail: "Pop!_OS 24.04 LTS, Python 3.12.12. 3203 passed, 29 skipped in 238.32s."
  - command: "TERM=dumb .venv/bin/coga megalaunch --help"
    status: passed
    head: 82610f1f4d7a35633ae1fc6c93a77832dda1b8e7
    base: 82be61fb535092d8c705b45c0596c107b5fca889
    detail: "The installed CLI rendered the picker and directory sweep instructions with no replay flag."
  - command: "coga validate --json --fix"
    status: passed
    head: 82610f1f4d7a35633ae1fc6c93a77832dda1b8e7
    base: 82be61fb535092d8c705b45c0596c107b5fca889
    detail: "In a disposable Git repo, all six seeded files retained their bytes and remained ignored after repair: a backup, picker selection, old failure marker, old tmp file, recurring ledger, and run record."
  - command: "PYTHONPATH=$PWD/src .venv/bin/coga validate --task simplify/3-retire-the-hidden-coga-state-directory --json"
    status: passed
    head: 82610f1f4d7a35633ae1fc6c93a77832dda1b8e7
    base: 82be61fb535092d8c705b45c0596c107b5fca889
    detail: "One task checked, zero issues or fixes."
  - command: "git diff --check origin/main...HEAD"
    status: passed
    head: 82610f1f4d7a35633ae1fc6c93a77832dda1b8e7
    base: 82be61fb535092d8c705b45c0596c107b5fca889
    detail: "Passed for the full branch diff."
```
