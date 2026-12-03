---
title: Remove the repo resource override path
status: active
owner: nicktoper
contexts:
- coga-dev/microkernel/objectives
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

Prompt layers and templates (`paths.RESOURCE_NAMES`: `prompt*.md`, `blackboard.md`, `ticket.md`, `retire.md`) are kernel source shipped with the package. Changing them is an ordinary source edit, not a user customization (owner, 2026-12-03, during design of v1/microkernel/add-coga-fork-to-find-and-copy-packaged-behavior). Remove the `<coga root>/resources/<name>` override mechanism so readers always use the packaged text.

Starting points (verify before implementing): `src/coga/paths.py` `repo_resources_dir()`, `resource_override_path()`, `resolve_resource_path()`, `load_resource()`/`read_resource()`/`read_ticket_template()` and `RESOURCE_NAMES`; callers `compose._resource()`, `blackboard.py`, `create.py`, `bootstrap/retire/ticket.py`; the resource check in `src/coga/validate.py`; the "Repo resource overrides" block in `src/coga/launch.py`; tests in `tests/test_launch.py`; docs `coga/prompt-composition` and `coga-dev/internals/compose`. Decide whether an existing `resources/` directory becomes a `coga validate` error (fail loud) or is simply ignored. Report removed lines per coga-dev/microkernel/objectives.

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

branch: coga/v1-microkernel-remove-the-repo-resource-override
base: main
remote: origin

## Decisions

- Leftover `<coga root>/resources` entry (dir, file, or broken link) is a
  `coga validate` **error** (`retired-resource-overrides`), not ignored: a
  repo that customized prompts would otherwise lose them silently on upgrade
  (fail loud). Check is `validate._check_retired_resources_dir` (os.path.lexists).
  Dream classifies it human-needed (`coga_edge.validate_drift`).
- `RepoResourceUnreadable` removed entirely; only `PackagedResourceMissing`
  remains for packaged reads (compose wraps it as `ComposeError`).
- `read_ticket_template` removed: the exactly-one `{description}` check on
  packaged text became a test (`test_packaged_ticket_template_has_one_description_placeholder`).
- Blackboard stock detection/projection now only knows the packaged stub, so
  `cfg` was dropped from `render_blackboard`, `without_stock_placeholder`,
  `prelaunch_blackboard_synthesis_reason[_text]`, and
  `mark._refuse_unsynthesized_draft_blackboard`. `{task_title}` substitution
  in `render_blackboard` is kept (template contract; packaged text has none today).
- Conduct-heading fallback (`_leading_heading(...) or "Session conduct"`) kept;
  its test now monkeypatches `compose.read_packaged_resource`.
- Added `docs/release-notes/resource-overrides.md` (upgrade note).

## Size evidence (coga-dev/microkernel/objectives)

Counting method: `git diff --numstat d2aa46f12 1aa73284d` over production
Python (core `src/coga`, edge `src/coga_edge`, ticket script
`bootstrap/retire/ticket.py`); tests/docs reported separately. All deletion,
no relocation.

- Production: 14 files, +101 / -379 (net -278). paths.py -104, blackboard.py
  -58 net, validate.py -54 net, compose.py -17 net, retire/ticket.py -18 net,
  launch.py -13 net.
- Removed entrypoints: `paths.RESOURCE_NAMES`, `RepoResourceUnreadable`,
  `repo_resources_dir`, `resource_override_path`, `resolve_resource_path`,
  `load_resource`, `read_resource`, `read_ticket_template`;
  `compose._override_path`; `blackboard._stock_templates`;
  `validate._check_repo_resources` (+ kinds `unknown-resource-override`,
  `unreadable-resource-override`); launch `--prompt-report`
  "Repo resource overrides:" block; 10 `except RepoResourceUnreadable` sites
  (launch, mark, commands/mark, commands/create, recurring, recurring_runner,
  authoring, validate x2, retire script) and `cfg` threading through
  blackboard readiness.
- Tests: 7 files, +54 / -490 (override tests removed; replaced by
  packaged-only, leftover-dir validate error, and template-placeholder tests).
- Docs: 6 files, +44 / -70, plus 18-line release note.

## Checks

- Targeted: `.venv/bin/python -m pytest -q tests/test_compose.py
  tests/test_validate.py tests/test_create.py tests/test_retire.py
  tests/test_blackboard.py tests/test_launch.py tests/test_mark.py` -> 606 passed.
- First full run (pre-commit tree): 2 failed (validate_drift classifier still
  listed old kinds; test_recurring override-retry test) -> both fixed, the
  two files then passed (338 passed). Full suite on committed head
  1aa73284d: 3369 passed, 29 skipped.
- pyflakes on all touched production files: no new warnings vs HEAD.
- `.venv/bin/coga validate` on this repo: no resources issue (warnings only,
  pre-existing).

## PR

```yaml
title: Remove the repo resource override path
author: claude
author_evidence: Implement session ran on Claude Opus 5.5 (claude-opus-5-5) under coga launch.
head: 1aa73284d67a51ce70d0a303dddba97b77d4dd01
base: d2aa46f127156048534055375f5c510215af5512
depth: deep
rationale: >-
  User-visible removal of a customization path plus a new validate error and
  signature changes across blackboard/compose/mark; no independent review yet.
implementation: >-
  Readers always use the packaged prompt layers and templates. The override
  helpers, RepoResourceUnreadable and its catch sites, the prompt-report
  override block, and the cfg plumbing for override-aware blackboard stock
  detection are deleted. coga validate errors on any leftover resources entry.
deviations: >-
  Kept render_blackboard's {task_title} substitution and the conduct-heading
  fallback, both now only reachable by a source edit.
limitations: >-
  Linux only. Existing repos with a resources directory now fail validate
  until they delete it (intended, documented in the release note).
files:
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: Drop RepoResourceUnreadable from the prepare-active error list.
  docs/contexts/coga-dev/internals/blackboard-io/SKILL.md: Describe packaged-only stock blackboard and ticket template.
  docs/contexts/coga-dev/internals/compose/SKILL.md: Replace Resource overrides with Packaged resources and the retired-override check.
  docs/release-notes/resource-overrides.md: Upgrade note for the removal and the new validate error.
  src/coga/blackboard.py: Packaged-only stock placeholder; drop cfg parameters.
  src/coga/commands/create.py: Drop RepoResourceUnreadable catch.
  src/coga/commands/mark.py: Drop RepoResourceUnreadable catch.
  src/coga/compose.py: Read fixed layers from the package only; drop override paths.
  src/coga/create.py: Read packaged blackboard and ticket template.
  src/coga/launch.py: Drop Repo resource overrides report block and catch.
  src/coga/mark.py: Drop cfg from readiness refusal and RepoResourceUnreadable from errors.
  src/coga/paths.py: Delete override helpers, RESOURCE_NAMES and RepoResourceUnreadable.
  src/coga/recurring.py: Drop RepoResourceUnreadable catch.
  src/coga/recurring_runner.py: Drop RepoResourceUnreadable catch.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md: Stock placeholder is packaged only.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md: Remove resources/<name> from the layout.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/prompt-composition/SKILL.md: Fixed layers are packaged kernel source; document the validate error.
  src/coga/resources/templates/coga/bootstrap/retire/ticket.py: Render the packaged retire.md directly.
  src/coga/validate.py: Replace override checks with retired-resource-overrides error.
  src/coga_edge/authoring.py: Drop RepoResourceUnreadable catch.
  src/coga_edge/validate_drift.py: Classify retired-resource-overrides as human-needed.
  tests/test_blackboard.py: Remove override tests; update projection calls.
  tests/test_compose.py: Assert packaged-only composition; monkeypatch heading fallback.
  tests/test_create.py: Pin one description placeholder; leftover override ignored.
  tests/test_launch.py: Remove prompt-report override test.
  tests/test_recurring.py: Remove override-retry test.
  tests/test_retire.py: Assert packaged retire body even with a leftover override.
  tests/test_validate.py: Leftover resources entry is an error; absent is clean.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Review is the next workflow step.
checks:
  - command: .venv/bin/python -m pytest -q tests/test_compose.py tests/test_validate.py tests/test_create.py tests/test_retire.py tests/test_blackboard.py tests/test_launch.py tests/test_mark.py
    status: passed
    head: 1aa73284d67a51ce70d0a303dddba97b77d4dd01
    base: d2aa46f127156048534055375f5c510215af5512
    detail: 606 passed.
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 1aa73284d67a51ce70d0a303dddba97b77d4dd01
    base: d2aa46f127156048534055375f5c510215af5512
    detail: 3369 passed, 29 skipped in 362s.
```

