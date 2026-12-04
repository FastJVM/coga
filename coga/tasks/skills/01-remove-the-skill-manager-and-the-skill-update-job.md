---
title: Remove the skill manager and the skill-update job
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga-dev/microkernel
- coga/skill-management
- coga/cli
- coga/recurring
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

Delete Coga's skill install/update machinery. Installing an external skill
is the agent's or human's business (`gh skill install --agent ...`, a copy);
Coga does not track, update, or report on it.

### Scope

- Remove the `bootstrap/skill-manage` command ticket and its code
  (`skill_manager.py` ~1,500 lines, `skill_update_pr.py` ~700, `ticket.py`),
  the `coga skill` and `coga skill-status` default aliases, and the `coga
  skill-update` alias.
- Remove the `recurring/skill-update` template, the `skill-update/run`
  workflow, the `bootstrap/skill-update` and `bootstrap/import` skills, and
  `coga_edge.skill_update`. No replacement recurring job.
- Remove the related tests (`tests/test_skill_manager.py`,
  `tests/test_skill_manage.py`, `tests/test_skill_update.py`, alias and
  packaging cases) and `required_package_resources.txt` entries.
- A repo whose `coga.toml` or schedule still names `skill-update` gets a
  clear diagnostic, not a crash (recurring scan / `coga validate`).
- In this repo: drop `coga/skills/clarity/.coga-source.json`; leave the
  installed third-party directories for 02/04 to decide.
- Docs: shrink `coga/skill-management` to resolution and attachment only
  (03 removes the rest), update `coga/cli`, `coga/recurring`, README,
  release notes. Grep `skill-update`, `skill-status`, `install-url`,
  `coga-source`, `gh skill`.

### Done when

- `coga skill`, `coga skill-status`, `coga skill-update` are gone from
  `coga --help` and the alias table; no shipped file names them except
  release notes.
- Test suite green.

### Series (owner decisions, 2026-12-03)

Coga stops managing skills. A composed skill is already identical to a
composed context (`compose.py` `_skill_layers` vs the context loop: whole
`SKILL.md` inline, only the layer title differs), and linked files are read
on demand because links never load content: that is the progressive
disclosure we want. Nothing in Coga needs a native agent skill. No installed
third-party skill in this repo (`google-agents-cli-*` x7, `clarity`,
`anthropic/skill-creator`, `competition-testing/hands-on-trial`) is attached
by any ticket or workflow. No recurring skill-update job replaces the
current one.

1. `skills/01-remove-the-skill-manager-and-the-skill-update-job`
2. `skills/02-delete-dead-and-google-bundled-skills-and-move-cog`
3. `skills/03-fold-skills-into-contexts-so-coga-composes-only-do`
4. `skills/04-migrate-existing-repos-and-frozen-tickets-off-skil`
   (lands with or right after 03; 03 must not break a repo before 04's
   migration exists).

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

branch: coga/skills-01-remove-the-skill-manager-and-the-skill
base: main
remote: origin

## Implementation

The owner approved removing this repo’s schedule entry and empty state carrier. Existing third-party directories remain available for the next tickets in the series.

## PR

```yaml
"title": "Remove skill management and the weekly update job"
"author": "codex"
"author_evidence": "Codex implemented this change in the attended session."
"head": "ebf24983fa8e93ca29d09a9826d1b5b135c9c01b"
"base": "3cc98a91a60f429b7017b49f6a8b5a6d3331ff22"
"depth": "deep"
"rationale": "Three public commands and a default recurring job were removed. Review the upgrade diagnostics,\
  \ package inventory and installed-wheel coverage."
"implementation": "Removes the manager, updater and their packaged entry points. Existing repos retain their\
  \ skill files and receive diagnostics for stale recurring configuration."
"deviations": "None. The owner approved removing this repo’s schedule entry and empty state carrier."
"limitations": "Per-change verification ran on Linux and Python 3.12. Native Windows, macOS and Python 3.11\
  \ release checks are deferred."
"files":
  "AGENTS.md": "Update the command, scheduling or package guidance after removing skill management."
  "README.md": "Document skill resolution and how to attach an externally supplied directory."
  "coga/recurring/jobs.toml": "Remove the retired job from this repo’s recurring selections."
  "coga/recurring/skill-update/ticket.md": "Remove this checkout’s empty state carrier for the retired job."
  "coga/skills/clarity/.coga-source.json": "Drop the obsolete updater record for the repo’s Clarity copy."
  "docs/contexts/coga-dev/codebase/SKILL.md": "Update the command, scheduling or package guidance after removing\
    \ skill management."
  "docs/contexts/coga-dev/codebase/gotchas/SKILL.md": "Update the command, scheduling or package guidance after\
    \ removing skill management."
  "docs/contexts/coga-dev/current-direction/SKILL.md": "Update the command, scheduling or package guidance\
    \ after removing skill management."
  "docs/contexts/coga-dev/internals/activity-capture/SKILL.md": "Update the command, scheduling or package\
    \ guidance after removing skill management."
  "docs/contexts/coga-dev/microkernel/SKILL.md": "Update the command, scheduling or package guidance after\
    \ removing skill management."
  "docs/contexts/coga-dev/packaging/SKILL.md": "Update the command, scheduling or package guidance after removing\
    \ skill management."
  "docs/release-notes/command-tickets.md": "Describe the removed commands and how to clean up old selections\
    \ and aliases."
  "src/coga/aliases.py": "Remove the three defaults and report malformed alias expansions."
  "src/coga/cli.py": "Remove obsolete command examples from the CLI implementation."
  "src/coga/commands/update.py": "Remove the updater from fresh recurring selections."
  "src/coga/config.py": "Remove obsolete command examples from the CLI implementation."
  "src/coga/dependencies.py": "Describe the remaining GitHub CLI dependency."
  "src/coga/recurring.py": "Give the schedule entry and remedy when a selected job has no definition."
  "src/coga/recurring_autofix.py": "Remove obsolete command examples from the CLI implementation."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md": "Update the command, scheduling\
    \ or package guidance after removing skill management."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md": "Update the command,\
    \ scheduling or package guidance after removing skill management."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/SKILL.md": "Keep the upgrade instructions\
    \ and runnable examples for surviving edge jobs."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md": "Keep the upgrade\
    \ instructions and runnable examples for surviving edge jobs."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md": "Update the command,\
    \ scheduling or package guidance after removing skill management."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md": "Update the command, scheduling\
    \ or package guidance after removing skill management."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md": "Update the\
    \ command, scheduling or package guidance after removing skill management."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md": "Update the command, scheduling\
    \ or package guidance after removing skill management."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/autofix/SKILL.md": "Update the command,\
    \ scheduling or package guidance after removing skill management."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md": "Update the command,\
    \ scheduling or package guidance after removing skill management."
  "src/coga/resources/templates/coga/bootstrap/contexts/coga/skill-management/SKILL.md": "Document skill resolution\
    \ and how to attach an externally supplied directory."
  "src/coga/resources/templates/coga/bootstrap/skill-manage/skill_manager.py": "Remove the packaged install,\
    \ update, status and PR command ticket."
  "src/coga/resources/templates/coga/bootstrap/skill-manage/skill_update_pr.py": "Remove the packaged install,\
    \ update, status and PR command ticket."
  "src/coga/resources/templates/coga/bootstrap/skill-manage/ticket.md": "Remove the packaged install, update,\
    \ status and PR command ticket."
  "src/coga/resources/templates/coga/bootstrap/skill-manage/ticket.py": "Remove the packaged install, update,\
    \ status and PR command ticket."
  "src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/contract-audit/SKILL.md": "Keep\
    \ Dream’s upstream documentation exclusion independent of the retired installer."
  "src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md": "Keep\
    \ Dream’s upstream documentation exclusion independent of the retired installer."
  "src/coga/resources/templates/coga/bootstrap/skills/bootstrap/import/SKILL.md": "Remove the packaged procedure\
    \ for managing external skills."
  "src/coga/resources/templates/coga/bootstrap/skills/bootstrap/skill-update/SKILL.md": "Remove the packaged\
    \ procedure for managing external skills."
  "src/coga/resources/templates/coga/bootstrap/skills/bootstrap/ticket/SKILL.md": "Remove the ticket authoring\
    \ dependency on the retired import procedure."
  "src/coga/resources/templates/coga/bootstrap/workflows/skill-update/run.md": "Remove the weekly updater implementation\
    \ and its packaged scheduling resources."
  "src/coga/resources/templates/coga/recurring/skill-update/ticket.md": "Remove the weekly updater implementation\
    \ and its packaged scheduling resources."
  "src/coga/resources/templates/coga/recurring/skill-update/ticket.py": "Remove the weekly updater implementation\
    \ and its packaged scheduling resources."
  "src/coga/resources/templates/coga/skills/_template/SKILL.md": "Explain path-based attachment in the starter\
    \ shipped to new repositories."
  "src/coga/validate.py": "Diagnose dangling recurring launch aliases and unused disabled selections."
  "src/coga_edge/skill_update.py": "Remove the weekly updater implementation and its packaged scheduling resources."
  "src/coga_edge/validate_drift.py": "Route configuration findings to the owner for review."
  "tests/fixtures/edge-migration/README.md": "Align recurring job fixtures and expectations with the remaining\
    \ packaged jobs."
  "tests/fixtures/edge-migration/skill-update-old-705.py": "Remove tests or fixtures dedicated to the retired\
    \ manager and weekly job."
  "tests/fixtures/edge-migration/skill-update-old-827.py": "Remove tests or fixtures dedicated to the retired\
    \ manager and weekly job."
  "tests/required_package_resources.txt": "Drop inventory requirements for retired resources."
  "tests/skill_manage_helpers.py": "Remove tests or fixtures dedicated to the retired manager and weekly job."
  "tests/test_aliases.py": "Check CLI help and alias registration after removal."
  "tests/test_cli.py": "Remove the obsolete read-only command case."
  "tests/test_commands.py": "Use a neutral job name for report layout coverage."
  "tests/test_edge_distribution.py": "Exercise migration and fork behavior with the remaining blocker-reminders\
    \ job."
  "tests/test_init.py": "Remove manager-specific setup while retaining the fresh-init subprocess checks."
  "tests/test_packaging.py": "Update resource ownership, navigation and installed-wheel checks."
  "tests/test_recurring_enter_exit.py": "Align recurring job fixtures and expectations with the remaining packaged\
    \ jobs."
  "tests/test_recurring_shims.py": "Align recurring job fixtures and expectations with the remaining packaged\
    \ jobs."
  "tests/test_recurring_state.py": "Exercise stale aliases, schedule entries, state carriers and valid local\
    \ definitions."
  "tests/test_run_state.py": "Remove allowances for deleted files."
  "tests/test_runner.py": "Keep target-directory failure reporting coverage on the remaining drift worker."
  "tests/test_skill_manage.py": "Remove tests or fixtures dedicated to the retired manager and weekly job."
  "tests/test_skill_manager.py": "Remove tests or fixtures dedicated to the retired manager and weekly job."
  "tests/test_skill_update.py": "Remove tests or fixtures dedicated to the retired manager and weekly job."
"review":
  "reviewer": "none"
  "kind": "none"
  "status": "not-run"
  "detail": "Independent peer review is the next workflow step."
"checks":
- "command": "PYTHONPATH=\"$PWD/src\" .venv/bin/python -m pytest -q"
  "status": "passed"
  "head": "ebf24983fa8e93ca29d09a9826d1b5b135c9c01b"
  "base": "3cc98a91a60f429b7017b49f6a8b5a6d3331ff22"
  "detail": "Pop!_OS 24.04 LTS, Python 3.12.12. 3197 passed, 30 skipped in 205.27s (0:03:25)"
- "command": "PYTHONPATH=\"$PWD/src\" .venv/bin/python -m coga.cli validate --json"
  "status": "passed"
  "head": "ebf24983fa8e93ca29d09a9826d1b5b135c9c01b"
  "base": "3cc98a91a60f429b7017b49f6a8b5a6d3331ff22"
  "detail": "Repo validation exited 0 with 80 warnings and zero errors."
- "command": "PYTHONPATH=\"$PWD/src\" .venv/bin/python -m coga.cli --help"
  "status": "passed"
  "head": "ebf24983fa8e93ca29d09a9826d1b5b135c9c01b"
  "base": "3cc98a91a60f429b7017b49f6a8b5a6d3331ff22"
  "detail": "Verified the command list contains launch and none of the three retired command names."
- "command": ".venv/bin/python \"$TMPDIR/check_wheel.py\""
  "status": "passed"
  "head": "ebf24983fa8e93ca29d09a9826d1b5b135c9c01b"
  "base": "3cc98a91a60f429b7017b49f6a8b5a6d3331ff22"
  "detail": "Built and inspected the wheel, installed it in a scratch target, verified both upgrade diagnostics\
    \ via the CLI and confirmed all three removed commands exit 2. The one-off script lived in launch scratch."
- "command": "git diff --check origin/main...HEAD"
  "status": "passed"
  "head": "ebf24983fa8e93ca29d09a9826d1b5b135c9c01b"
  "base": "3cc98a91a60f429b7017b49f6a8b5a6d3331ff22"
  "detail": "No whitespace errors."
```
