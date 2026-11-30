---
title: Restore coga-init contracts and a delete topic that siblings cite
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

Filed by Dream recurring/dream, period 2026-W48 (run 20261125T175534Z), Phase 6 disposition of Phase 2/3 findings.

Two shipped contexts are cited as the owner of contracts they no longer hold.
- G49 (ks-11): src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md no longer states the agent-CLI requirement, the [agents.*] comment-out, the user key, or the [layout] contexts contract. These pages still delegate those contracts to coga/init: docs/contexts/coga-dev/current-direction l.149, docs/contexts/coga-dev/internals/agent-config l.63, src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration l.110, src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout l.136, src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task l.69, and src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md ('linked from init').
- G8 (ks-05): src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md l.35 routes coga delete to a topic that says nothing about delete.

Decision needed (where each contract lives, per coga/knowledge): restore them in coga/init, or repoint each citer to the actual owner. Add a short 'Deleting a task' paragraph where delete belongs, for example coga/tickets or coga/tickets/discovery, and route the cli row there. Acceptance: every citer resolves to text that states the contract, and tests/test_packaging.py passes.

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

pr: https://github.com/FastJVM/coga/pull/1303
branch: coga/restore-coga-init-contracts-and-a-delete-topic-t-3d889b
base: main
remote: origin
reviewed: df510463ebd9753432f12cf6fa5176a75b971ea1

## Implement handoff

Decision (per coga/knowledge, one owner per contract): restore the contracts in
coga/init rather than repoint citers. init's 239-line page was cut to 16 lines in
1099f14c3 ("Checkpoint plain Git workflow migration"); the old text was not
restored verbatim because that commit also changed init (no auto-commit, Git
optional). New sections were written from current `src/coga/commands/init.py`
(`_require_user_name`, `_setup_initialized_clone`, `print_agent_scan`,
`_configure_agent_tables`, `_template_contexts_destination`) and
`coga.dependencies.agent_cli_missing_message`.

- coga/init: + The operator's name, Agent CLIs, Contexts location, Migrating
  existing definitions.
- Citers now deep-link: current-direction & internals/agent-config & first-task ->
  #agent-clis; configuration -> #the-operators-name; context-layout ->
  #contexts-location; package-definitions-migration -> #migrating-existing-definitions.
- Delete: new "## Deleting a task" at the end of coga/tickets/discovery (from
  `coga/delete_task.py`); cli row routes to it; tickets leaf list and discovery
  description mention it.

## Peer review

The branch is reconciled with `origin/main`. The review correction clarifies
when init requests an agent CLI, what Git can recover after deletion, and
which topics own those contracts. Python 3.11's `Path.rglob("SKILL.md")`
skips the dangling symlink in the failed config test. The base and reviewed
head show the same failure with the same interpreter and dependencies.

## PR

```yaml
title: Restore coga/init contracts and a delete topic that siblings cite
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented the change under coga launch. Codex authored
  the corrective documentation commit during peer review.
head: df510463ebd9753432f12cf6fa5176a75b971ea1
base: 999a441c452550f41f1ad2c17330578bfb79fbae
depth: deep
rationale: >-
  Review verified the documentation against the CLI code and the Linux
  suite passed on Python 3.12. The Python 3.11 receipt records a failure
  reproduced on the base.
implementation: >-
  Restores the user-key, agent-CLI scan and comment-out, missing-CLI remedy,
  [layout] contexts relocation and definition-migration contracts in
  coga/init. The citing topics link to the relevant sections. The CLI index
  and deletion skill link to Deleting a task in coga/tickets/discovery.
deviations: >-
  The restored init sections follow current code because the older text
  predates the plain-Git changes.
limitations: >-
  Native Windows and macOS verification deferred to release per coga-dev/testing.
files:
  docs/contexts/coga-dev/current-direction/SKILL.md: "Link the agent CLI policy to its contract."
  docs/contexts/coga-dev/internals/agent-config/SKILL.md: "Link to the init scan and table-selection contract."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "Route delete to its owning section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Link to the local user contract."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md: "Link to fresh scaffold relocation."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md: "Link to the missing-CLI remedy."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md: "Restore the delegated setup contracts."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md: "Link back to the init migration section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md: "List deletion in the discovery topic."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md: "Document both deletion entry points and tracked-file recovery."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/delete-task/SKILL.md: "Link deletion procedure to the behavior contract."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: df510463ebd9753432f12cf6fa5176a75b971ea1
  base: 999a441c452550f41f1ad2c17330578bfb79fbae
  detail: >-
    Codex reviewed the full diff in a separate session from Claude's
    implementation. Checked init, config, launch, guided authoring and
    deletion against the documented behavior. Codex wrote the review fixes
    and checked them on the resulting head. All 12 added local links and
    anchors resolved. A disposable Git repo verified deletion of both
    ticket forms, sibling preservation, unchanged audit and HEAD, and
    recovery of tracked files. No open findings in the documentation diff.
checks:
  - command: 'TERM=dumb PYTHONPATH="$PWD/src" /tmp/coga-init-review-vjgcbb4r/venv/bin/python -m pytest -q tests/test_packaging.py'
    status: passed
    head: df510463ebd9753432f12cf6fa5176a75b971ea1
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: "Pop!_OS 24.04 LTS, Python 3.11.15. 43 passed in 13.49s."
  - command: 'TERM=dumb PYTHONPATH="$PWD/src" /tmp/coga-init-review-vjgcbb4r/venv/bin/python -m pytest -q'
    status: failed
    head: df510463ebd9753432f12cf6fa5176a75b971ea1
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.11.15. 3283 passed, 29 skipped and 1 failed
      in 175.12s. The same interpreter and dependencies reproduced
      tests/test_config.py::test_layout_context_artifact_symlink_rejected on
      the exported base in 0.34s.
  - command: 'TERM=dumb PYTHONPATH="$PWD/src" .venv/bin/python -m pytest -q'
    status: passed
    head: df510463ebd9753432f12cf6fa5176a75b971ea1
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: "Pop!_OS 24.04 LTS, Python 3.12.12. 3284 passed and 29 skipped in 175.94s."
  - command: 'git diff --check origin/main...HEAD'
    status: passed
    head: df510463ebd9753432f12cf6fa5176a75b971ea1
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: "The committed diff has no whitespace errors."
```
