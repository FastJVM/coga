---
title: Delete dead and Google bundled skills and move Coga-dev skills into this repo
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga/knowledge
- coga/context-layout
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

Shrink the package's bundled skills before the fold in 03.

### Delete from the package

- `coga/show` (restates the `bootstrap/show` command ticket),
  `coga/ticket/finalize` (no shipped reference; check
  `tests/test_authoring.py`), `bootstrap/delete-task` (a pointer to
  `coga/tickets/discovery#deleting-a-task`; let Dream cite that topic).
- Google integrations, no replacement: `coga/gmail` (+ `gmail.py`,
  `requirements.txt`), `coga/google-calendar` (+ `gcal.py`,
  `requirements.txt`), `coga/calendar-reminder`.
- `bootstrap/import` if 01 has not already.

### Move out of the package into this repo

Coga-dev-only: `coga/releasing`, `coga/testing/clean-install`,
`coga/testing/clean-install/macos-aws`, `.../windows-aws`,
`coga/recurring/verify`. Put them under this repo's local tree (as contexts
if 03 has landed, else `coga/skills/`), and drop the shipped link from
`coga/recurring` to `recurring/verify`. Repoint `v1/10`, `11`, `12`, `14`.

### Also

- Decide the fate of the unused third-party installs in this repo
  (`google-agents-cli-*`, `clarity`, `anthropic/skill-creator`,
  `competition-testing/hands-on-trial`): delete unless the owner names a use.
- Delete the local `marketing/write-post` skill that depended on Clarity.
- Update `required_package_resources.txt`, packaging tests, and every
  shipped reference.

### Done when

- None of the listed refs ship; `coga validate` and the suite are green;
  the Coga-dev procedures still resolve in this repo.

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

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/skills-02-delete-dead-and-google-bundled-skills-
base: main
remote: origin

## Handoff (implement)

- Implementation commit `db501039e` on the branch; already current with
  `origin/main` (ticket-enter rebase: up to date).
- Decision (owner, this session): Dream `cleanup-orphan-markers` drops its
  delete-skill file gate and names `coga run delete-task` (always registered
  in `runner.RECIPES`), citing `coga/tickets/discovery#deleting-a-task`.
  Repos lose the option to override that step with a local skill file.
- Kept verbatim on purpose: the legacy `dream-phase-5-{old,new,fork}` passages
  in `coga/edge-code/edge-code-upgrades.md` and `tests/fixtures/edge-migration/`
  still say `bootstrap/delete-task`; they match text frozen in existing repos.
  Only the current `dissolve-dream-phase-5` target was updated.
- Owner confirmed during peer review that the local `marketing/write-post`
  procedure can go with Clarity. Its craft step required Clarity's guides and scripts.
- Ticket-state path updates for v1/07, v1/11, the Windows walk follow-up,
  and skills/04 are published on the base through Coga's state publisher.
  v1/10 and v1/14 already use the local paths. v1/12 names the runbooks
  without a package path. Prior PR receipts retain their original paths.
- Now moot: `fix-the-google-skills-dead-helper-invocation-paths` (owner to
  cancel); `fix-coga-show` may also be affected.

## Peer review

- Codex reviewed Claude's implementation independently. The owner requested
  removal of the marketing skill after its Clarity dependency was identified.
  Codex also corrected the shipped skill starter and limited the mixed-candidate
  cleanup report's deletion instruction to eligible tickets.
- The branch validator and the validator from `origin/main` report identical
  issues against the same tickets, including 24 legacy draft statuses and
  70 warnings. The owner accepted this baseline exception subject to a passing
  Linux suite. Ticket status migration belongs to simplify/11.

## PR

```yaml
title: Delete dead and Google bundled skills and move Coga-dev skills into this
  repo
author: claude
author_evidence: Attended implement session run by Claude (claude-opus-5-5) with
  the owner present.
head: db501039ed6eff8f928257d4223fc8b6fc151d7b
base: 20cfd31c93c6974f72decf5604f0c4714fc9a7b6
depth: skim
rationale: Mostly deletions and path moves of Markdown skills; the one behavior
  change is Dream cleanup-orphan-markers dropping its delete-skill file gate. Read
  the description for that and for the verbatim legacy migration passages.
implementation: Deletes coga/show, coga/ticket/finalize, bootstrap/delete-task and
  the three Google skills from the package; moves coga/releasing, coga/testing/clean-install
  (+macos-aws, windows-aws) and coga/recurring/verify to coga/skills/; removes unused
  third-party installs; repoints shipped and docs references and the v1 tickets.
deviations: bootstrap/import was already gone (skills/01). Legacy migration passages
  in coga/edge-code/edge-code-upgrades.md and tests/fixtures/edge-migration still
  name bootstrap/delete-task on purpose, because they quote text frozen in existing
  repos. The /resolved/ placeholder packaging check was deleted because no shipped
  resource uses the convention any more.
limitations: Edits to other tickets' bodies (v1/07, v1/11, simplify/1, simplify/log/4,
  fix-the-windows-aws-walk-step-and-add-the-v1-14-at) repoint links to the moved
  skills; they live under coga/tasks/** so they are not in this branch and need
  a separate commit on main. The parked ticket fix-the-google-skills-dead-helper-invocation-paths
  is now moot. Clean-install and release procedures were not executed; only their
  location changed.
files:
  .github/workflows/release.yml: Repoint the releasing skill path in a comment.
  coga/skills/anthropic/skill-creator/ATTRIBUTION.md: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/LICENSE.txt: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/SKILL.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/agents/analyzer.md: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/agents/comparator.md: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/agents/grader.md: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/assets/eval_review.html: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/eval-viewer/generate_review.py: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/eval-viewer/viewer.html: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/references/schemas.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/scripts/__init__.py: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/scripts/aggregate_benchmark.py: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/scripts/generate_report.py: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/scripts/improve_description.py: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/scripts/package_skill.py: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/scripts/quick_validate.py: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/scripts/run_eval.py: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/scripts/run_loop.py: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/anthropic/skill-creator/scripts/utils.py: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/clarity/LICENSE: Unused third-party install deleted; no ticket or
    workflow attaches it.
  coga/skills/clarity/SKILL.md: Unused third-party install deleted; no ticket or
    workflow attaches it.
  coga/skills/clarity/references/edit.md: Unused third-party install deleted; no
    ticket or workflow attaches it.
  coga/skills/clarity/references/interview.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/clarity/references/longform.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/clarity/references/medium.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/clarity/references/review.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/clarity/scripts/prose_stats.py: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/clarity/scripts/strip_markdown.py: Unused third-party install deleted;
    no ticket or workflow attaches it.
  src/coga/resources/templates/coga/bootstrap/skills/coga/recurring/verify/SKILL.md: Coga-dev-only
    skill moved out of the package to this repo's coga/skills/ (old path).
  coga/skills/coga/recurring/verify/SKILL.md: Coga-dev-only skill moved out of the
    package (new local path).
  src/coga/resources/templates/coga/bootstrap/skills/coga/releasing/SKILL.md: Coga-dev-only
    skill moved out of the package to this repo's coga/skills/ (old path).
  coga/skills/coga/releasing/SKILL.md: Coga-dev-only skill moved out of the package
    (new local path).
  src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/SKILL.md: Coga-dev-only
    skill moved out of the package to this repo's coga/skills/ (old path).
  coga/skills/coga/testing/clean-install/SKILL.md: Coga-dev-only skill moved out
    of the package (new local path).
  coga/skills/coga/testing/clean-install/human-walk/SKILL.md: Repoint links to the
    moved clean-install harness skills.
  src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/macos-aws/SKILL.md: Coga-dev-only
    skill moved out of the package to this repo's coga/skills/ (old path).
  coga/skills/coga/testing/clean-install/macos-aws/SKILL.md: Coga-dev-only skill
    moved out of the package (new local path).
  src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/windows-aws/SKILL.md: Coga-dev-only
    skill moved out of the package to this repo's coga/skills/ (old path).
  coga/skills/coga/testing/clean-install/windows-aws/SKILL.md: Coga-dev-only skill
    moved out of the package (new local path).
  coga/skills/competition-testing/hands-on-trial/SKILL.md: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-adk-code/SKILL.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/google-agents-cli-adk-code/references/adk-go-workflows.md: Unused
    third-party install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-adk-code/references/adk-go.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-adk-code/references/adk-python-live.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-adk-code/references/adk-python-workflows.md: Unused
    third-party install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-adk-code/references/adk-python.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-adk-code/references/adk-workflows.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-adk-code/references/recipes.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-adk-code/references/samples.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-deploy/SKILL.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/google-agents-cli-deploy/references/agent-runtime.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-deploy/references/batch-inference.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-deploy/references/cicd-pipeline.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-deploy/references/cloud-run.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-deploy/references/cmek.md: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-deploy/references/gke.md: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-deploy/references/terraform-patterns.md: Unused
    third-party install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-deploy/references/testing-deployed-agents.md: Unused
    third-party install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-eval/SKILL.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/google-agents-cli-eval/references/advanced-commands.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-eval/references/builtin-tools-eval.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-eval/references/dataset_schema.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-eval/references/live-eval.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-eval/references/metrics-guide.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-eval/references/multimodal-eval.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-eval/references/user-simulation.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-observability/SKILL.md: Unused third-party install
    deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-observability/references/adk-docs.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-observability/references/bigquery-agent-analytics.md: Unused
    third-party install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-observability/references/cloud-trace-and-logging.md: Unused
    third-party install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-observability/references/feedback-mechanism.md: Unused
    third-party install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-publish/SKILL.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/google-agents-cli-scaffold/SKILL.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/google-agents-cli-scaffold/references/flags.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-workflow/SKILL.md: Unused third-party install deleted;
    no ticket or workflow attaches it.
  coga/skills/google-agents-cli-workflow/references/brainstorming.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-workflow/references/commands.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-workflow/references/extension.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-workflow/references/internals.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-workflow/references/spec-template.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  coga/skills/google-agents-cli-workflow/references/terminology.md: Unused third-party
    install deleted; no ticket or workflow attaches it.
  docs/README.md: Repoint index links to the moved Coga-dev skills.
  docs/contexts/coga-dev/codebase/SKILL.md: Repoint the coga/releasing link.
  docs/contexts/coga-dev/testing/SKILL.md: Repoint clean-install and releasing links.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md: Update
    only the current dissolve-dream-phase-5 target passage to match Dream; legacy
    passages stay verbatim.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: Drop
    the shipped link to the moved coga/recurring/verify skill.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/delete-task/SKILL.md: Pointer
    skill deleted; Dream now cites coga/tickets/discovery and the delete-task recipe.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/cleanup-orphan-markers/SKILL.md: Name
    the coga run delete-task recipe and cite coga/tickets/discovery instead of the
    deleted skill.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/cleanup-orphan-markers/run.py: Remove
    the delete-skill file gate; the recipe always ships.
  src/coga/resources/templates/coga/bootstrap/skills/coga/calendar-reminder/SKILL.md: Google
    skill deleted with no replacement.
  src/coga/resources/templates/coga/bootstrap/skills/coga/gmail/SKILL.md: Google
    skill deleted with no replacement.
  src/coga/resources/templates/coga/bootstrap/skills/coga/gmail/gmail.py: Google
    skill deleted with no replacement.
  src/coga/resources/templates/coga/bootstrap/skills/coga/gmail/requirements.txt: Google
    skill deleted with no replacement.
  src/coga/resources/templates/coga/bootstrap/skills/coga/google-calendar/SKILL.md: Google
    skill deleted with no replacement.
  src/coga/resources/templates/coga/bootstrap/skills/coga/google-calendar/gcal.py: Google
    skill deleted with no replacement.
  src/coga/resources/templates/coga/bootstrap/skills/coga/google-calendar/requirements.txt: Google
    skill deleted with no replacement.
  src/coga/resources/templates/coga/bootstrap/skills/coga/show/SKILL.md: Dead skill
    restating the bootstrap/show command ticket; deleted.
  src/coga/resources/templates/coga/bootstrap/skills/coga/ticket/finalize/SKILL.md: Unreferenced
    shipped skill; deleted.
  src/coga/resources/templates/coga/recurring/dream/ticket.md: Phase 5 names the
    delete-task recipe instead of the deleted skill.
  tests/required_package_resources.txt: Drop the deleted and moved package paths.
  tests/test_authoring.py: Drop the test of the deleted ticket/finalize skill.
  tests/test_commands.py: Comment no longer names the deleted skill.
  tests/test_dream_validate_drift.py: Use a still-shipped script path in a classifier
    fixture.
  tests/test_dream_worker_templates.py: Assert the cleanup contract names the recipe,
    not the deleted skill.
  tests/test_google_helpers.py: Tests for the deleted Google helpers.
  tests/test_init.py: Rename a fake local skill away from a deleted ref.
  tests/test_packaging.py: Drop moved and deleted paths and the /resolved/ placeholder
    check only the Google skills used.
  tests/test_recurring_state.py: Resolve a still-shipped nested skill instead of
    coga/show.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Independent review is the next workflow step (peer-review).
checks:
- command: .venv/bin/python -m pytest -q -p no:cacheprovider
  status: passed
  head: db501039ed6eff8f928257d4223fc8b6fc151d7b
  base: 20cfd31c93c6974f72decf5604f0c4714fc9a7b6
  detail: 3128 passed, 27 skipped in 255s on Linux (Python 3.12 venv).
- command: coga validate --json
  status: passed
  head: db501039ed6eff8f928257d4223fc8b6fc151d7b
  base: 20cfd31c93c6974f72decf5604f0c4714fc9a7b6
  detail: 0 errors; 70 pre-existing warnings (obsolete-key, unfrozen-workflow, empty-description,
    large-blackboard), none from this change.
- command: resolve_skill_path for the moved and deleted refs
  status: passed
  head: db501039ed6eff8f928257d4223fc8b6fc151d7b
  base: 20cfd31c93c6974f72decf5604f0c4714fc9a7b6
  detail: The five moved refs resolve to coga/skills/; the deleted refs and third-party
    installs resolve to None.

```
