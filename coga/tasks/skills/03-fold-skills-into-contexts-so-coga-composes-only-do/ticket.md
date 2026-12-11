---
title: Fold skills into contexts so Coga composes only docs
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga-dev/microkernel
- coga/knowledge
- coga/prompt-composition
- coga/workflows
- coga/context-layout
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
  - name: review-design
    assignee: owner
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
step: 7 (review)
agent: claude
---

## Description

Coga keeps one kind of composed knowledge: docs attached as contexts. Today
the kernel also has "skills". A composed skill is the same thing as a composed
context: the whole `SKILL.md` is inlined and only the layer title differs.
Skills still cost a second resolver, a second override tree
(`coga/skills/`), a generated agent view (`coga/.agent-skills/` plus
`.claude/skills/coga` and `.codex/skills/coga` links), separate validation
kinds, and a second idea for authors to learn. This ticket removes the skill
concept from the kernel. Procedures become contexts, step scripts move beside
the workflows, and job-specific docs move beside their owning job. Existing
repos keep working through a small read-compat shim that 04 migrates away and
deletes.

Owner decisions taken in this design step (2026-12-10, attended):

- Workflow steps name shared procedure docs with a step-level `contexts:`
  list, resolved by the same resolver as ticket `contexts:`. The step
  procedures become user contexts under `coga/steps/`.
- 03 ships a read-compat shim so it can merge before 04. 04 migrates repos
  and deletes the shim.
- The `bootstrap/ticket` interview procedure becomes the user context
  `coga/tickets/authoring/interview`. The authoring projection attaches it
  through `contexts:`.

Base: this branch builds on 02 (PR #1350, deletes and moves `coga/show`,
`coga/ticket/finalize`, `bootstrap/delete-task`, the Google skills,
`coga/releasing`, `coga/testing/*` and `coga/recurring/verify`). Rebase on
`main` after 02 merges. Refs removed by 02 are not covered here.

### Acceptance criteria

- [ ] `src/coga/resources/templates/coga/bootstrap/skills/` no longer exists.
      Every file it held after 02 is moved, folded or deleted as listed under
      "Where each bundled skill goes".
- [ ] A workflow step accepts `contexts:` (a list of context refs). `freeze()`
      writes it into the snapshot when it is non-empty. Compose renders each
      step context as a layer in the position step skills hold today, titled
      `Current step: <step> — <ref>`. A step with no `contexts:` and no legacy
      skills still composes its inline `## <step>` section as it does today.
- [ ] Every composed context layer (ticket contexts and step contexts) and
      the repo `context.md` layer begins with one line naming its source file:
      `Source: <path>`. The path is relative to the checkout root when the file
      is inside the checkout, else absolute (packaged copies). An agent can
      resolve the doc's relative links from it. The `--prompt-report` byte
      counts include the line.
- [ ] Every shipped workflow composes its step procedure without a skill ref:
      `code/*` and `docs/with-review` through step `contexts:` refs under
      `coga/steps/`. `direct/body` and `recurring/body` use
      `coga/steps/direct/body`. `blocker-reminders/run` uses an inline
      `## remind` section.
- [ ] `run:`, `enter:`, `exit:` and `[session] exit` keep their ref strings
      (`git/ticket-enter` and so on). They resolve to
      `<coga root>/workflows/_scripts/<ref>/run.py`, else the packaged
      `bootstrap/workflows/_scripts/<ref>/run.py`. No frozen ticket or config
      changes for scripts. `git/_lib` moves to `workflows/_scripts/git/_lib/`
      and is found by the renamed `coga.paths.script_library(ref)`.
- [ ] Removed from the kernel: `resolve_skill_path`, `skill_unresolved`,
      `missing_skill_message`, `skill_resolution_paths`, `skill_path`,
      `skill_dir`, `bootstrap_skill_path`, `bootstrap_skill_dir`,
      `skills_root`, `bundled_skills_root`, `resolve_skill_library`,
      `script_skill_library`, `_REMOVED_BUNDLED_SKILL_MESSAGES` (all in
      `paths.py`), `compose._skill_layers` / `_resolve_skill` /
      `_missing_skill_message`, `agent_skills.py`,
      `launch._refresh_agent_skills_for_launch`, init's
      `_link_skills_for_agents` / `_AGENT_SKILL_DIRS`,
      `update.packaged_bootstrap_skills_dir`, the `skills/_template` scaffold,
      `Ticket.skills`, `create_task(skills=)`, and `WorkflowStep.skills`.
      Only the shim module below may still name skills, plus the uninstall
      and gitignore cleanup it lists.
- [ ] The shim keeps an unmigrated repo working:
      - A frozen step `skills:` entry, a ticket-level `skills:` entry, and a
        local workflow definition's step `skills:` entry each compose.
      - A legacy local script override at `coga/skills/<ref>/run.py` still
        runs.
      - `coga validate` reports each use as one `legacy-skills` warning.
        The warning names the file and says 04's migration fixes it.
- [ ] `coga init` no longer creates `coga/.agent-skills/` or the
      `.claude/skills/coga` and `.codex/skills/coga` links, and launch no
      longer refreshes them. `coga uninstall` still removes those links and
      the view when present, and the managed `.gitignore` block keeps their
      entries until 04.
- [ ] `coga/skill-management` is deleted. Every shipped and Coga-dev topic,
      the README, the prompt resources (`prompt.md`, `prompt-ticket.md`,
      `prompt-queue.md`, `prompt-megalaunch.md`), the ticket template
      (`resources/ticket.md`) and the `_template` starters stop describing
      skills as a Coga concept. The surfaces to fix are listed in Context.
      `coga/knowledge` keeps fact versus procedure as an authoring convention
      for contexts.
- [ ] `python -m pytest` is green. On this repo, before 04, `coga validate`
      shows no new errors versus `main`, only `legacy-skills` warnings.
      Every active ticket here still produces a prompt with
      `coga launch <ref> --prompt-report`; spot-check this ticket, a
      `code/with-review` ticket and a recurring period.

### Proposed shape

Order of work: steps 1 to 3 first, since they keep the suite runnable. Then
move content (step 4), then delete (step 5), then docs (step 6).

**1. Step contexts (`src/coga/workflow.py`, `src/coga/compose.py`).**
- `WorkflowStep` gains `contexts: tuple[str, ...]`. `_parse_step` validates
  it the way it validates `skills` today (a list of non-empty strings).
  `skills:` stays parseable only as `legacy_skills` for the shim.
  `Workflow.freeze()` writes `contexts` when it is non-empty and
  `skills` only when `legacy_skills` is non-empty. A current definition never
  writes `skills: []`.
- `compose._step_layers` composes, in order:
  - each frozen step `contexts:` ref, through `resolve_context_path` with
    the same missing-ref `ComposeError` as ticket contexts (factor the ticket
    loop's body into one `_context_layer(cfg, ref, title, layer_id, slug)`
    helper used by both);
  - then any legacy `skills:` through the shim.
  When both lists are empty it falls back to the inline section as today.
  The layer ids `workflow_skill` and `top_level_skill` become `step_context`.
  A shim-composed layer uses `legacy_skill`, so `--prompt-report` shows what
  still needs migrating.
- `PromptLayer` already carries `path`. `_section` (or `PromptLayer.rendered`)
  prepends `Source: <display path>` for layers whose id is `ticket_context`,
  `step_context`, `legacy_skill` or `repo_context`. Display path: relative to
  `find_checkout_root(cfg.repo_root)` when the file is under it, else
  absolute. Do not add it to the inline workflow section, resources or
  ticket regions. Tests in `tests/test_compose.py` assert the line for a
  local context, a packaged context and a step context.

**2. Script resolution (`src/coga/paths.py`, `src/coga/launch_script.py`).**
- Replace `resolve_skill_library(coga_os, ref)` with
  `resolve_script_library(coga_os, ref)`. It returns
  `<coga_os>/workflows/_scripts/<ref>` when that exists, else the shim's
  legacy local `<coga_os>/skills/<ref>` when that holds a `run.py`, else
  packaged `bootstrap/workflows/_scripts/<ref>`. Keep the same ref validation
  and `FileNotFoundError` behaviour.
- Rename `script_skill_library` to `script_library` with the same root
  discovery (`COGA_COGA_OS_ROOT`, else `discover_coga_os_root`). Update every
  packaged caller: the Git step scripts, `code/merge-pr`, and
  `bootstrap/migrate-step-scripts/ticket.py`.
- `launch_script.resolve_step_script` and `prepare_launch_hook` call the new
  resolver. `format_bridge` hard-codes the packaged
  `bootstrap/workflows/_scripts/git/migration-publish/run.py`.
- `workflows/_scripts/` is already invisible to workflow listing, because
  `paths` skips underscore-prefixed parts. Add a test that `_scripts` refs
  never list as workflows or groups.

**3. Shim (`src/coga/legacy_skills.py`, new; the only module that may say
"skill" besides uninstall and gitignore cleanup).**
- `LEGACY_SKILL_REFS: dict[str, str | None]` maps each old bundled step ref to
  its context ref. `code/implement`, `code/peer-review`, `code/design`,
  `code/review-design`, `code/self-qa` and `code/address-pr-comments` map to
  `coga/steps/<same>`. `direct/body` maps to `coga/steps/direct/body`.
  `bootstrap/ticket` maps to `coga/tickets/authoring/interview`.
  `coga/blockers/remind` maps to `None`, meaning use the live workflow's
  inline section.
- `legacy_skill_layers(cfg, refs, *, step_name, slug)`: a mapped ref composes
  that context. An unmapped ref composes a local
  `<coga root>/skills/<ref>/SKILL.md` when present. Otherwise it raises
  `ComposeError`, naming the ref, the paths checked, and that 04's migration
  converts it.
- Called from compose for frozen step `skills:` and ticket-level `skills:`
  (read raw from `ticket.frontmatter`, since `Ticket.skills` goes away).
- `legacy_skill_issues(cfg) -> list[Issue]` feeds `validate` with
  `legacy-skills` warnings for:
  - ticket `skills:`;
  - frozen step `skills:`;
  - local workflow step `skills:`;
  - a non-empty `coga/skills/` tree;
  - a legacy script override under `coga/skills/<ref>/run.py`;
  - leftover `.agent-skills` / agent links.
- Keep `skills` in `ticket.CANONICAL_TICKET_KEYS` and
  `validate.OPTIONAL_TASK_KEYS` while the shim lives.

**4. Move content (package resources).** See "Where each bundled skill goes"
in Context. Each move is `git mv` plus link fixes. New user contexts get the
`name` and `description` frontmatter and must satisfy `REQUIRED_BOOTSTRAP_CONTEXT_REFS`
and topic size rules. `coga/tickets/authoring/interview` closes with a
`Size exception:` sentence: it is one procedure read whole in one authoring
session.
- In `bootstrap/ticket/ticket.py`, the authoring projection replaces
  `fm["skills"] = [AUTHORING_SKILL]` with: append
  `coga/tickets/authoring/interview` to `fm["contexts"]` (no duplicates), and
  remove any `skills` key. `bootstrap/ticket/ticket.md` drops `skills:`. Its
  `## Context` names the interview context instead of the skill. The
  `AUTHORING_SKILL` constant also serves as the stateless identity
  (`bootstrap/ticket`), so keep that value under a clearer name.
- Dream: its supporting docs and workers move under the template directory
  `recurring/dream/`. The Dream body prints the effective definition
  directory with a one-liner over a new
  `coga.recurring.script_definition_dir(name)`. It uses the same root
  discovery as `script_library` and returns
  `resolve_template_source(cfg, name).definition_dir`, so a state-only local
  carrier never shadows the package. Phase 1/5 commands become
  `python "<dir>/validate-drift/run.py"` and so on.
  `bootstrap/delete-task` references are already gone after 02.

**5. Delete (`src/coga/`).** Remove the symbols listed in the acceptance
criteria, then fix their callers:
- `create.create_task`: drop `skills`. Step-ref validation checks step
  `contexts:` with `resolve_context_path`, as ticket contexts already are.
- `recurring.assert_template_workflow`: check step `contexts:` refs
  instead of skills.
- `validate`:
  - `_check_frontmatter_schema` and `_check_step_shape` accept step
    `contexts`;
  - `_check_refs` resolves step contexts as `broken-context`;
  - `_check_recurring_templates` replaces
    `broken-recurring-template-skill` with a context check;
  - `_check_shebang_executables` scans `workflows/_scripts` roots instead
    of skills roots;
  - `_check_workflow_shape` (`frozen_step.get("skills") or
    frozen_step.get("run")`) also counts `contexts`;
  - remove the `broken-skill` kind, and update Dream's `validate-drift/run.py`
    kind table to match.
- `launch.py` and `commands/init.py`: drop agent-view refresh and linking.
  `commands/update.py`: drop `packaged_bootstrap_skills_dir` and the
  `skills/_template` scaffold, and keep `_HOST_GITIGNORE_BODY` entries
  (shim). `commands/uninstall.py` keeps link removal.
- `step_gate.py` docstring.

**6. Docs and tests.** Fix every surface in the Context list in the same PR
(`coga/knowledge` sync rule). Update `tests/required_package_resources.txt`,
`tests/test_packaging.py` (new owners, no `bootstrap/skills` tree,
`REQUIRED_BOOTSTRAP_CONTEXT_REFS` additions), and the seeded fixture
`tests/fixtures/seeded-repo/coga/workflows/code/with-review.md` (step
`contexts:`). Rename skill-named tests:
- `test_code_*_skill.py` and `test_address_pr_comments_skill.py` become
  step-context tests;
- `test_bootstrap_ticket_skill_template.py` becomes an interview-context
  test;
- `test_retro_skill_template.py` and `test_dream_skill_scripts.py` become
  Dream template tests.

Add shim tests: a fixture with a frozen `skills: [code/implement]` step, a
ticket `skills:`, a local `coga/skills/foo/SKILL.md`, and a local
`coga/skills/git/ticket-enter/run.py`. Each composes or runs, and validate
warns `legacy-skills`.

### Out of scope

- Migrating repos, frozen tickets, local workflows, `coga/skills/` trees,
  agent links and `.gitignore` entries, plus deleting the shim: 04.
- Renaming the `SKILL.md` filename of contexts, or the `name` and
  `description` frontmatter contract.
- Any change to contexts' resolution rules, artifact checks or the
  `[layout] contexts` setting.
- Changing step-script semantics (`enter`/`exit`/`run` timing, env, secrets).
- Collapsing or renaming the `code/*` workflows.
- New features in moved procedures. Content moves verbatim apart from link,
  ref and wording fixes required by the move.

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

### Where each bundled skill goes (after 02)

Paths are under `src/coga/resources/templates/coga/`. `S/` is
`bootstrap/skills/`, `W/` is `bootstrap/workflows/`, `C/` is
`bootstrap/contexts/`.

| From | To |
| --- | --- |
| `S/code/implement`, `peer-review`, `design`, `review-design`, `self-qa`, `address-pr-comments` | `C/coga/steps/code/<same>/SKILL.md`; workflows name them under step `contexts:` |
| `S/direct/body` | `C/coga/steps/direct/body/SKILL.md` (used by `W/direct/body.md`, `W/recurring/body.md`) |
| `S/coga/blockers/remind` | inline `## remind` in `W/blocker-reminders/run.md`; fix `recurring/blocker-reminders/ticket.md` |
| `S/code/open-pr` (legacy pointer) | text folded into the legacy `## open-pr` inline sections of the `code/*` and `docs/with-review` workflows; deleted |
| `S/bootstrap/ticket` | `C/coga/tickets/authoring/interview/SKILL.md` |
| `S/git/{ticket-enter,ticket-exit,recurring-enter,recurring-exit,recurring-publish,push-and-open-pr,open-branch,session-exit,migration-publish}`, `S/code/merge-pr` | `W/_scripts/<same ref>/` (`run.py` and helpers; `SKILL.md` renamed `README.md`, as an uncomposed script doc) |
| `S/git/_lib` | `W/_scripts/git/_lib/` |
| `S/bootstrap/dream/scan/{scan-protocol,knowledge-scan,contract-audit}` | `recurring/dream/scan/<name>.md`, except the ownership sections below |
| `S/bootstrap/dream/tasks/{validate-drift,cleanup-orphan-markers}` | `recurring/dream/<name>/` (`run.py` + `README.md`) |
| `S/retro/done-ticket` | `recurring/dream/retro-done-ticket.md` (the knowledge topic's Retro link repoints) |

`scan-protocol`'s "Repo identity", "Rule A — path ownership in a client
repo" and "Rule B — source-of-truth ownership" sections are shared ownership
facts. Extract them into a child topic `coga/context-layout/ownership`
rather than `coga/context-layout` itself: the parent is already near the size
limit. `scan-protocol` links that topic.

Recurring creation copies only `ticket.py`, so Dream's supporting files are
read from the definition directory, never from the period task
(`coga/knowledge`, "Keep maintenance instructions separate").

### Code facts the change rests on

- `compose.resolve_prompt_layers` builds ticket contexts in a loop over
  `ticket.contexts` through `paths.resolve_context_path`. Then it calls
  `_skill_layers` for each `ticket.skills` ref and `_step_layers` for the
  current step. `_step_layers` composes step skills when the frozen step
  lists any, else `Workflow.instructions_for(name)` from the live definition.
  This is the fallback the new step `contexts:` slot reuses.
- `PromptLayer.rendered` returns `_section(self.title, self.text)`. The
  `path` field is recorded but never rendered, so no layer shows its source
  file today. This is the progressive-disclosure gap.
- `compose._task_path_for_prompt` is the existing precedent for showing a
  repo-relative path in the prompt.
- `launch_script.resolve_step_script(cfg, run)` resolves `run:`, and
  through `prepare_launch_hook` also `enter`/`exit` (`step_scripts._run`), the
  session exit (`session.py`, `config.Config.session_exit` default
  `git/session-exit`) and `recurring_runner.RECURRING_STATE_PUBLISHER`
  (`git/recurring-exit`). All go through `paths.resolve_skill_library`, so
  changing that one resolver moves every script.
- `format_bridge` builds the `git/migration-publish` path with
  `packaged_template_path("bootstrap", "skills", ...)` directly.
- Packaged scripts import `git/_lib` through
  `sys.path.insert(0, str(script_skill_library("git/_lib")))`.
- `paths` workflow listing skips any path part starting with `_`, so
  `W/_scripts/` never lists as a workflow.
- `bootstrap/ticket/ticket.py` builds the authoring projection by setting
  `fm["skills"] = [AUTHORING_SKILL]` and removing `step`. `AUTHORING_SKILL`
  is also passed as `stateless_identity` and compared with
  `COGA_TASK_SLUG`.
- `recurring.TemplateSource.definition_dir` is the effective definition
  directory, either a repo override or the package. A local
  `coga/recurring/<name>/` may be a state-only carrier, so a plain local-first
  directory check is wrong for Dream's files.
- `commands/update._HOST_GITIGNORE_BODY` owns the managed `.gitignore` lines
  for the agent links. `commands/uninstall._AGENT_SKILL_DIRS` removes them.

### Doc surfaces to update in the same PR

Shipped topics (`C/coga/`): `skill-management` (delete), `prompt-composition`
(layer list, step contexts, `Source:` line, What each layer reads),
`workflows` (step `contexts:`, scripts under `_scripts`), `context-layout`
(layout tree drops `skills/` and `.agent-skills/`; resolution paragraph),
`knowledge` (owner table row "Reusable process" → a context; procedure versus
fact as convention), `tickets` and `tickets/authoring`, `script-tickets`,
`edge-code` and `edge-code-upgrades.md`, `git`, `recurring`,
`recurring/templates`, `extension-model`, `architecture`, `first-task`,
`uninstall`, `changing-coga`, `pr-publication`, `configuration`,
`cli`. Coga-dev topics (`docs/contexts/coga-dev/`): `microkernel` (script
paths, `script_library`), `codebase` and `codebase/gotchas`, `packaging`,
`current-direction`, `internals/compose`, `testing`. Also `README.md`, `AGENTS.md`
(the definitions-owner paragraph names "skills"), the prompt resources and
`resources/ticket.md` guide. Grep for `skills:`, `SKILL.md` used as "a skill",
`bootstrap/skills`, `coga/skills`, `.agent-skills`, `script_skill_library`,
`resolve_skill`.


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

pr: https://github.com/FastJVM/coga/pull/1352
reviewed: dff497b3accb162a29d0ec27f8714d2852116447
branch: coga/skills-03-fold-skills-into-contexts-so-coga-comp
base: main
remote: origin

## PR

```yaml
title: Fold skills into contexts so Coga composes only docs
author: claude
author_evidence: >-
  Claude implemented the change. Codex independently reviewed that implementation, then authored and verified
  the review fixes.
head: dff497b3accb162a29d0ec27f8714d2852116447
base: e5d5166707265922667ac9ec02cdf8bd0db45b75
depth: deep
rationale: >-
  The kernel, packaged procedures and existing ticket schemas change together. Review the migration and the
  upgrade instructions before merging.
implementation: >-
  Workflow steps attach contexts. Ticket, step and repo documents carry source paths. Scripts resolve under
  workflows/_scripts, and Dream reads workers from its definition directory. Invalid procedure attachments,
  stale override trees and missing step contexts fail visibly. The branch includes all 165 schema-only ticket
  migrations and preserves the PR procedure for each frozen step that uses it.
deviations: >-
  The owner selected a direct cutover without a compatibility shim or migration command and explicitly approved
  including the 165 schema migrations in the code PR. This ticket’s own state and all logs follow normal base
  publication.
limitations: >-
  This branch includes the product changes from PR #1350. Land #1350 first and refresh the branch before merging
  if the base changes. For adopting repos, coordinate code and data in one rollout. Convert ticket and frozen
  or live workflow step procedure refs to contexts. Use coga/steps/code/<name> or coga/steps/direct/body for
  shipped procedures. Preserve custom procedures under the configured contexts root. Preserve the inline procedure
  for each open-pr or blocker reminder step. Remove coga/skill-management refs, move script overrides and git/_lib
  under workflows/_scripts, and remove the old skills tree, generated view and agent links. Reconcile existing
  Dream period bodies and worker forks against coga/edge-code. Ticket 04 remains an owner follow-up.
files:
  .github/workflows/release.yml: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  .gitignore: >-
    Managed block drops agent skill link entries.
  AGENTS.md: >-
    Docs describe the context-only model.
  README.md: >-
    Docs describe the context-only model.
  coga/.gitignore: >-
    Drops the agent skill view entry.
  coga/skills/anthropic/skill-creator/ATTRIBUTION.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/LICENSE.txt: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/agents/analyzer.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/agents/comparator.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/agents/grader.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/assets/eval_review.html: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/eval-viewer/generate_review.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/eval-viewer/viewer.html: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/references/schemas.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/scripts/__init__.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/scripts/aggregate_benchmark.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/scripts/generate_report.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/scripts/improve_description.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/scripts/package_skill.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/scripts/quick_validate.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/scripts/run_eval.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/scripts/run_loop.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/anthropic/skill-creator/scripts/utils.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/clarity/LICENSE: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/clarity/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/clarity/references/edit.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/clarity/references/interview.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/clarity/references/longform.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/clarity/references/medium.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/clarity/references/review.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/clarity/scripts/prose_stats.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/clarity/scripts/strip_markdown.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/coga/testing/clean-install/human-walk/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/coga/testing/clean-install/human-walk/operator-guide.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  coga/skills/coga/testing/fresh-vm/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  coga/skills/coga/usage-report/post/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  coga/skills/competition-testing/hands-on-trial/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-adk-code/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-adk-code/references/adk-go-workflows.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-adk-code/references/adk-go.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-adk-code/references/adk-python-live.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-adk-code/references/adk-python-workflows.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-adk-code/references/adk-python.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-adk-code/references/adk-workflows.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-adk-code/references/recipes.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-adk-code/references/samples.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-deploy/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-deploy/references/agent-runtime.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-deploy/references/batch-inference.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-deploy/references/cicd-pipeline.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-deploy/references/cloud-run.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-deploy/references/cmek.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-deploy/references/gke.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-deploy/references/terraform-patterns.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-deploy/references/testing-deployed-agents.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-eval/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-eval/references/advanced-commands.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-eval/references/builtin-tools-eval.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-eval/references/dataset_schema.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-eval/references/live-eval.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-eval/references/metrics-guide.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-eval/references/multimodal-eval.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-eval/references/user-simulation.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-observability/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-observability/references/adk-docs.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-observability/references/bigquery-agent-analytics.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-observability/references/cloud-trace-and-logging.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-observability/references/feedback-mechanism.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-publish/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-scaffold/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-scaffold/references/flags.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-workflow/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-workflow/references/brainstorming.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-workflow/references/commands.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-workflow/references/extension.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-workflow/references/internals.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-workflow/references/spec-template.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/google-agents-cli-workflow/references/terminology.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/skills/marketing/write-post/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  coga/tasks/_v2/acceptance-criteria/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/add-a-failed-terminal-status/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/add-an-applying-a-batch-of-verdicts-section-to-the/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/add-dev-testing-setup-skill/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/add-relay-skill-search-with-candidate-eval/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/affordable-macos-testing-on-owned-macs-and-per-min/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/auto-persist-dirty-launch-worktrees-to-pushed-bran/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/autofix/name-cross-repo-retire-follow-ups-with-the-repo-th/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/autofix/tear-down-launched-sessions-when-mark-done-signal/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/automerge-ticket/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/autotrigger-ticket-type/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/capture-report-series-google-drive-folder-ids-in-a/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/carry-the-apply-the-register-amendment-step-in-a-w/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/debug-surface-for-recurring-tasks-streamed-output/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/document-contexts-as-prompt-payload-not-tags-princ/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/document-design-pivot-in-blackboard-convention/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/document-interactive-recurring-sweep-hazard-in-rel/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/document-parent-orchestrates-child-script-tasks-pa/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/document-recurring-template-live-vs-packaged-sync/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/document-untrusted-tool-output-verify-through-grou/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/dream-recurring-persist-done-stop-inline-delete/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/dream-runs-a-full-documentation-consistency-audit/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/dream-s-own-blackboard-trips-large-blackboard-ever/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/drop-bundled-skill-twin-rows-from-the-skill-update/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/exclude-dev-tree-agent-skill-symlink-views-from-th/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/fail-validation-when-local-user-is-required-for-ex/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/gh-merge-requirement/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/identify-blocking-issues/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/implement-accepted-ticket-interview-improvements/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/install-smoke-ci-matrix/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/issue-inbox-slack/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/launch-locks/checkout-exclusivity-lock/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/launch-locks/ticket-ownership-lock/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/let-notification-webhooks-resolve-1password-refere/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/make-agent-sandboxes-reach-user-local-tooling-with/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/marketing/build-the-launch-plan/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/marketing/demo-hackability-ask-claude-to-add-a-command-live/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/marketing/why-i-would-keep-using-coga/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/measure-relay-prompt-scope-and-agent-precision/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/minimal-ci-run-pytest-on-prs-and-tags/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/move-some-alerts-to-coga-important-instead-of-coga/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/move-the-non-executable-script-validate-contract-i/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/name-where-ticket-checkout-reservation-receipts-li/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/propagate-local-coga-config-into-worktrees/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/record-the-two-self-qa-hazards-from-done-ticket-bl/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/register-a-real-domain-for-relay/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/relay-design-repositories/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/remove-the-twin-check-and-the-twin-concept/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/rename-workflow-primitive-to-playbook/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/repair-ticket-referents-when-a-referent-is-renamed/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/rewrite-the-coga-dev-current-direction-native-wind/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/route-large-blackboard-validate-issues-as-state-ed/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/run-recurring-agent-templates-off-the-control-bran/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/ship-a-shared-recurring-reminder-engine-battery/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/skill-for-split-into-sibling-ticket-discipline/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/skill-update-aborts-on-uncommitted-log-file/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/split-context-to-doc-user-accessible-and-editable/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/stop-dream-double-reporting-large-blackboards/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/sync-support-files-and-bare-ticket-authoring/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/triage-open-tickets-whose-premise-dream-found-sati/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/use-worktree-when-starting-a-dev-task/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/validate-drift-empty-description-23-title-only-tic/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/validate-drift-stuck-in-progress-11-in-progress-ti/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/validate-drift-unfrozen-workflow-11-hand-authored/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/validate-tickets-on-hand-edit-gap-outside-relay-co/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/verify-dream-under-codex-on-the-real-repo-w40/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/_v2/where-have-code-review-disappeared/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/add-coga-sync-to-run-a-ticket-s-exit-script-manual/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/add-the-megalaunch-dependency-resolution-append-lo/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/adjudicate-the-eight-premise-dead-v2-drafts/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/autofix/preflight-the-sweep-checkout-before-creating-recur/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/correct-migration-claims-the-fix-stale-branch-s-fi/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/correct-script-tickets-on-which-supervisor-variabl/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/correct-three-stale-doc-claims-that-pr-1279-also-e/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/decide-whether-coga-retire-runs-retro-on-canceled/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/define-the-api-equivalent-cost-proxy-and-price-tab/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/define-the-split-a-ticket-mechanic-shared-by-code/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/digest-can-clobber-recurring-last-serviced-period/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/dream-template-follow-ups-after-pr-1298-and-pr-130/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/drop-the-lease-and-publication-promise-from-the-ad/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/fix-stale-doc-references-left-by-the-plain-git-mig/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/fix-the-google-skills-dead-helper-invocation-paths/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/fix-the-windows-aws-walk-step-and-add-the-v1-14-at/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/give-recurring-runs-their-own-enter-and-exit-step/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/in-workflwo-manage-beter-on-off-better-it-s-creati/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/interview-the-owner-on-the-17-title-only-v2-stubs/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/let-dream-retro-handle-period-tickets-that-were-ne/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/make-retro-check-inbound-doc-links-before-deleting/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/marketing/fix-installer/add-gemini-as-an-agent-coga-can-drive/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/marketing/research-how-agents-make-delegated-decisions-geo/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/migrate-in-flight-branch-tickets-after-step-script/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/move-launch-temporaries-out-of-hidden-coga-into-a/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/move-the-assembler-trial-evidence-out-of-the-shipp/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/nightly-auto-drain-run-for-ready-tickets/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/no-durable-runbook-covers-running-coga-headless/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/nothing-exercises-python-3-11-the-declared-floor/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/overnight/1-opt-tickets-into-megalaunch-with-a-megalaunch-fi/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/overnight/2-make-megalaunch-loop-until-no-approved-work-is-l/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/overnight/3-batch-tickets-that-launch-an-ordered-list-of-tic/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/phase-0-audit-is-complete-per-the-plan-but-still-i/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/premise-check-2026-w39-25-parked-drafts-need-a-ver/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/premise-check-2026-w40-8-parked-drafts-need-a-verd/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/record-the-python-3-11-artifact-symlink-test-failu/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/remove-the-in-progress-status/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/remove-the-retired-per-repo-coga-install-from-coga/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/report-an-unknown-or-directory-workflow-name-witho/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/restore-coga-init-contracts-and-a-delete-topic-tha/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/retire-canceled-tickets-without-retro/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/run-a-workflow-step-script-that-publishes-only-the/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/say-in-coga-git-that-coga-tasks-deliverables-have/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/scrub-the-service-account-token-from-the-launch-ch/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/session-publish-refuses-a-carried-ticket-on-its-ow/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/ship-a-shared-recurring-reminder-engine-battery/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/1-simplify-recurring-around-copied-run-tickets/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/10-run-recurring-work-in-a-temporary-worktree/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/11-migrate-draft-and-paused-tickets-to-the-new-sta/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/13-auto-run-the-one-shot-migrations-in-old-format/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/2-dissolve-coga-edge-into-ticket-and-skill-code/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/3-retire-the-hidden-coga-state-directory/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/5-rethink-ticket-statuses/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/6-remove-recurring-clone-scope/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/7-prepare-recurring-checkout-and-dedupe-all-by-rep/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/8-turn-recurring-autofix-into-an-ordinary-job/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/log/1-make-every-ticket-directory-form/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/log/2-move-the-recurring-ledger-and-creation-time-out/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/log/3-write-ticket-events-to-the-ticket-s-own-log/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/log/4-publish-session-logs-at-session-end/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/simplify/log/5-migrate-existing-tickets-and-the-audit-log/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/skills/01-remove-the-skill-manager-and-the-skill-update-job/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/skills/02-delete-dead-and-google-bundled-skills-and-move-cog/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/skills/04-migrate-existing-repos-and-frozen-tickets-off-skil/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/stop-shipped-dream-scan-skills-presenting-coga-rep/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/stop-the-shipped-bootstrap-import-skill-presenting/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/stop-the-test-suite-from-deleting-files-in-the-rea/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/sweep-orphan-tmp-trees-that-contain-read-only-dire/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/tell-agents-never-to-git-commit-coga-task-and-log/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/triage-the-v2-parking-area-empty-descriptions-prem/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/02-webhook-for-slack-is-public/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/04-script-or-agent-one-executor-model-and-one-launch/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/05-launch-on-a-stale-feature-branch-leaves-projected/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/06-handle-gh-not-being-installed-by-default/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/07-wire-agent-skills-on-windows-without-symlink-pr/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/08-make-coga-s-built-in-commands-agent-agnostic/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/09-make-adding-a-third-agent-one-registry-edit/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/10-test-install-on-windows/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/11-verify-the-macos-full-suite-procedure-on-the-ec/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/12-complete-the-authenticated-clean-install-audit/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/13-verify-posthog-telemetry-with-the-live-clean-wheel/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/14-publish-coga-1-0-as-the-final-v1-step/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/close-tickets-whose-pr-merged/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/microkernel/12-make-packaged-behavior-discoverable-and-editable/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/microkernel/13-move-ticket-authoring-to-a-command-ticket/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/microkernel/14-move-skill-management-to-command-tickets/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/microkernel/15-lifecycle-verbs-to-ticket-operations/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/microkernel/17-move-autoclose-to-the-edge/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/microkernel/add-coga-fork-to-find-and-copy-packaged-behavior/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/microkernel/remove-the-repo-resource-override-path/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/v1/no-weird-state-in-personal-dir/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/validate-drift-large-blackboard-live-ticket-blackb/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/validate-drift-obsolete-key-frozen-workflow-steps/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/validate-drift-stuck-in-progress-in-progress-ticke/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/validate-drift-unfrozen-workflow-canceled-tickets/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/validate-drift-unsynthesized-draft-blackboard-four/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/tasks/warn-when-coga-delete-or-coga-retire-leaves-a-live/ticket.md: >-
    Migrate procedure attachments in place. Ticket lifecycle fields and body are preserved.
  coga/workflows/usage-report/post.md: >-
    Repo migration: step skills become contexts.
  docs/README.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  docs/contexts/coga-dev/codebase/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  docs/contexts/coga-dev/current-direction/SKILL.md: >-
    Docs describe the context-only model.
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: >-
    Docs describe the context-only model.
  docs/contexts/coga-dev/internals/compose/SKILL.md: >-
    Docs describe the context-only model.
  docs/contexts/coga-dev/internals/recurring-admission/SKILL.md: >-
    Docs describe the context-only model.
  docs/contexts/coga-dev/microkernel/SKILL.md: >-
    Docs describe the context-only model.
  docs/contexts/coga-dev/microkernel/objectives/SKILL.md: >-
    Docs describe the context-only model.
  docs/contexts/coga-dev/packaging/SKILL.md: >-
    Docs describe the context-only model.
  docs/contexts/coga-dev/recurring/verify/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  docs/contexts/coga-dev/releasing/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  docs/contexts/coga-dev/testing/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  docs/contexts/coga-dev/testing/agent-trials/SKILL.md: >-
    Docs describe the context-only model.
  docs/contexts/coga-dev/testing/clean-install/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  docs/contexts/coga-dev/testing/clean-install/human-walk/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  docs/contexts/coga-dev/testing/clean-install/human-walk/operator-guide.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  docs/contexts/coga-dev/testing/clean-install/macos-aws/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  docs/contexts/coga-dev/testing/clean-install/windows-aws/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  docs/contexts/coga-dev/testing/fresh-vm/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  docs/contexts/coga-dev/usage-report/post/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  pyproject.toml: >-
    Drops the skills/_template build rules.
  scripts/clean-install/aws-mac.sh: >-
    Points at the coga-dev clean-install topic.
  scripts/clean-install/aws-windows.sh: >-
    Points at the coga-dev clean-install topic.
  scripts/clean-install/container.sh: >-
    Release check probes the packaged implement step context.
  scripts/clean-install/windows-walk.ps1: >-
    Points at the coga-dev clean-install topic.
  src/coga/agent_skills.py: >-
    Skill tree, loader or agent skill view removed; contexts replace it.
  src/coga/commands/init.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/commands/sync.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/commands/uninstall.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/commands/update.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/compose.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/config.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/create.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/format_bridge.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/launch.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/launch_script.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/oscompat.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/paths.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/recurring.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/recurring_runner.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/repl_supervisor.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/resources/prompt-megalaunch.md: >-
    Prompt/ticket wording describes contexts and step contexts.
  src/coga/resources/prompt-queue.md: >-
    Prompt/ticket wording describes contexts and step contexts.
  src/coga/resources/prompt-ticket.md: >-
    Prompt/ticket wording describes contexts and step contexts.
  src/coga/resources/prompt.md: >-
    Prompt/ticket wording describes contexts and step contexts.
  src/coga/resources/templates/coga/.gitignore: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/address-pr-comments/ticket.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/ownership/SKILL.md: >-
    New topic owning repo identity and ownership Rules A/B.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/human-assist/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/prompt-composition/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/sandboxes/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/skill-management/SKILL.md: >-
    Skill tree, loader or agent skill view removed; contexts replace it.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/address-pr-comments/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/design/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/implement/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/peer-review/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/review-design/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/self-qa/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/direct/body/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/interview/SKILL.md: >-
    Ticket interview becomes the coga/tickets/authoring/interview context.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/uninstall/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/migrate-step-scripts/ticket.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/migrate-step-scripts/ticket.py: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/orient/ticket.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/recurring-promote/promotion.py: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/recurring-promote/ticket.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/recurring-promote/ticket.py: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/delete-task/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/contract-audit/SKILL.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/scan-protocol/SKILL.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/cleanup-orphan-markers/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/cleanup-orphan-markers/run.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/SKILL.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/run.py: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/ticket/SKILL.md: >-
    Ticket interview becomes the coga/tickets/authoring/interview context.
  src/coga/resources/templates/coga/bootstrap/skills/code/address-pr-comments/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/skills/code/design/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/skills/code/implement/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/skills/code/merge-pr/SKILL.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/code/merge-pr/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/code/open-pr/SKILL.md: >-
    Skill tree, loader or agent skill view removed; contexts replace it.
  src/coga/resources/templates/coga/bootstrap/skills/code/peer-review/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/skills/code/review-design/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/skills/code/self-qa/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/skills/coga/blockers/remind/SKILL.md: >-
    Skill tree, loader or agent skill view removed; contexts replace it.
  src/coga/resources/templates/coga/bootstrap/skills/coga/calendar-reminder/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/coga/gmail/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/coga/gmail/gmail.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/coga/gmail/requirements.txt: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/coga/google-calendar/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/coga/google-calendar/gcal.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/coga/google-calendar/requirements.txt: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/coga/recurring/verify/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  src/coga/resources/templates/coga/bootstrap/skills/coga/releasing/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  src/coga/resources/templates/coga/bootstrap/skills/coga/show/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/macos-aws/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/windows-aws/SKILL.md: >-
    Coga-dev procedure becomes a local coga-dev topic.
  src/coga/resources/templates/coga/bootstrap/skills/coga/ticket/finalize/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/bootstrap/skills/direct/body/SKILL.md: >-
    Step procedure becomes a step context under coga/steps.
  src/coga/resources/templates/coga/bootstrap/skills/git/_lib/git_workflow.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/_lib/recurring_publication.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/_lib/ticket_git.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/migration-publish/SKILL.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/migration-publish/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/open-branch/SKILL.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/open-branch/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/push-and-open-pr/SKILL.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/push-and-open-pr/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/SKILL.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/SKILL.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-publish/SKILL.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-publish/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/session-exit/SKILL.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/session-exit/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/session-exit/session_publish.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/SKILL.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-exit/SKILL.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-exit/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/skills/retro/done-ticket/SKILL.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/bootstrap/ticket/ticket.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/ticket/ticket.py: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/code/merge-pr/README.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/code/merge-pr/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/git_workflow.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/recurring_publication.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/ticket_git.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/migration-publish/README.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/migration-publish/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/open-branch/README.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/open-branch/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/push-and-open-pr/README.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/push-and-open-pr/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-enter/README.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-enter/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-exit/README.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-exit/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-publish/README.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/recurring-publish/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/README.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/session_publish.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/README.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/README.md: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/run.py: >-
    Step script moves to workflows/_scripts, resolved local-first.
  src/coga/resources/templates/coga/bootstrap/workflows/blackboard-size/run.md: >-
    Shipped workflow steps attach contexts; folded open-pr/remind text inline.
  src/coga/resources/templates/coga/bootstrap/workflows/blocker-reminders/run.md: >-
    Shipped workflow steps attach contexts; folded open-pr/remind text inline.
  src/coga/resources/templates/coga/bootstrap/workflows/code/agent-merge.md: >-
    Shipped workflow steps attach contexts; folded open-pr/remind text inline.
  src/coga/resources/templates/coga/bootstrap/workflows/code/design-then-implement.md: >-
    Shipped workflow steps attach contexts; folded open-pr/remind text inline.
  src/coga/resources/templates/coga/bootstrap/workflows/code/with-review.md: >-
    Shipped workflow steps attach contexts; folded open-pr/remind text inline.
  src/coga/resources/templates/coga/bootstrap/workflows/code/with-self-review.md: >-
    Shipped workflow steps attach contexts; folded open-pr/remind text inline.
  src/coga/resources/templates/coga/bootstrap/workflows/direct/body.md: >-
    Shipped workflow steps attach contexts; folded open-pr/remind text inline.
  src/coga/resources/templates/coga/bootstrap/workflows/docs/with-review.md: >-
    Shipped workflow steps attach contexts; folded open-pr/remind text inline.
  src/coga/resources/templates/coga/bootstrap/workflows/draft-for-human.md: >-
    Supply the open-pr procedure for three parked tickets with a frozen step of that name.
  src/coga/resources/templates/coga/bootstrap/workflows/recurring/body.md: >-
    Shipped workflow steps attach contexts; folded open-pr/remind text inline.
  src/coga/resources/templates/coga/bootstrap/workflows/trim-log/run.md: >-
    Shipped workflow steps attach contexts; folded open-pr/remind text inline.
  src/coga/resources/templates/coga/coga.toml: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/contexts/_template/SKILL.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/recurring/dream/cleanup-orphan-markers/README.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/recurring/dream/cleanup-orphan-markers/run.py: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/recurring/dream/retro-done-ticket.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/recurring/dream/scan/contract-audit.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/recurring/dream/scan/knowledge-scan.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/recurring/dream/scan/scan-protocol.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/recurring/dream/ticket.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/recurring/dream/validate-drift/README.md: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/recurring/dream/validate-drift/run.py: >-
    Dream worker or doc moves beside its recurring definition.
  src/coga/resources/templates/coga/skills/_template/SKILL.md: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  src/coga/resources/templates/coga/tasks/coga-build/ticket.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/templates/coga/workflows/_template.md: >-
    Shipped docs, tickets and scripts describe contexts and step scripts.
  src/coga/resources/ticket.md: >-
    Prompt/ticket wording describes contexts and step contexts.
  src/coga/session.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/skill.py: >-
    Skill tree, loader or agent skill view removed; contexts replace it.
  src/coga/step_gate.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/step_scripts.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/tasks.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/ticket.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/validate.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  src/coga/workflow.py: >-
    Kernel: compose step contexts with Source lines, resolve scripts, reject skills keys.
  tests/conftest.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/fixtures/edge-migration/README.md: >-
    Tests follow step contexts, script roots and Source lines.
  tests/fixtures/edge-migration/dream-edge.md: >-
    Tests follow step contexts, script roots and Source lines.
  tests/fixtures/edge-migration/dream-old.md: >-
    Tests follow step contexts, script roots and Source lines.
  tests/fixtures/seeded-repo/coga/contexts/infra/testing-conventions/SKILL.md: >-
    Test renamed for the context/script model.
  tests/fixtures/seeded-repo/coga/skills/direct/body/SKILL.md: >-
    Skill tree, loader or agent skill view removed; contexts replace it.
  tests/fixtures/seeded-repo/coga/skills/infra/testing-conventions/SKILL.md: >-
    Test renamed for the context/script model.
  tests/fixtures/seeded-repo/coga/tasks/auto/deterministic-repo-check/ticket.md: >-
    Tests follow step contexts, script roots and Source lines.
  tests/fixtures/seeded-repo/coga/tasks/auto/triage-inbound-email/ticket.md: >-
    Tests follow step contexts, script roots and Source lines.
  tests/fixtures/seeded-repo/coga/tasks/declined-dream-finding/ticket.md: >-
    Tests follow step contexts, script roots and Source lines.
  tests/fixtures/seeded-repo/coga/tasks/recurring/watchdog-example/ticket.md: >-
    Tests follow step contexts, script roots and Source lines.
  tests/fixtures/seeded-repo/coga/workflows/code/with-review.md: >-
    Tests follow step contexts, script roots and Source lines.
  tests/fixtures/seeded-repo/coga/workflows/direct/body.md: >-
    Tests follow step contexts, script roots and Source lines.
  tests/fixtures/seeded-repo/coga/workflows/trim-log/run.md: >-
    Tests follow step contexts, script roots and Source lines.
  tests/packaged_code.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/required_package_resources.txt: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  tests/test_address_pr_comments_skill.py: >-
    Skill tree, loader or agent skill view removed; contexts replace it.
  tests/test_authoring.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  tests/test_bootstrap_ticket_skill_template.py: >-
    Test renamed for the context/script model.
  tests/test_bootstrap_workflow_review_sections.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_code_design_skill.py: >-
    Skill tree, loader or agent skill view removed; contexts replace it.
  tests/test_code_implement_skill.py: >-
    Skill tree, loader or agent skill view removed; contexts replace it.
  tests/test_commands.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  tests/test_compose.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_config.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_create.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_dream_retro_template.py: >-
    Test renamed for the context/script model.
  tests/test_dream_scripts.py: >-
    Test renamed for the context/script model.
  tests/test_dream_skill_scripts.py: >-
    Test renamed for the context/script model.
  tests/test_dream_validate_drift.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  tests/test_dream_worker_templates.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  tests/test_edge_distribution.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_format_bridge.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_google_helpers.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  tests/test_init.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  tests/test_launch.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_launch_script.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_megalaunch.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_migrate_step_scripts.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_open_pr.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_packaging.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  tests/test_paths.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_primitives.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_recurring.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_recurring_enter_exit.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_recurring_state.py: >-
    Stacked 02 base (PR #1350): delete dead and Google bundled skills.
  tests/test_retire.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_retro_skill_template.py: >-
    Test renamed for the context/script model.
  tests/test_runner.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_session_exit.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_smoke.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_step_context_address_pr_comments.py: >-
    Step-context test renamed from its skill-named file.
  tests/test_step_context_code_design.py: >-
    Step-context test renamed from its skill-named file.
  tests/test_step_context_code_implement.py: >-
    Step-context test renamed from its skill-named file.
  tests/test_step_scripts.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_ticket.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_ticket_authoring_interview.py: >-
    Test renamed for the context/script model.
  tests/test_ticket_enter_exit.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_uninstall.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_usage_report.py: >-
    Tests follow step contexts, script roots and Source lines.
  tests/test_validate.py: >-
    Tests follow step contexts, script roots and Source lines.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: dff497b3accb162a29d0ec27f8714d2852116447
  base: e5d5166707265922667ac9ec02cdf8bd0db45b75
  detail: >-
    Independent review of Claude’s implementation. Codex authored the corrections, added regression coverage,
    verified the final tree and audited all 165 ticket changes. No unresolved code findings.
checks:
- command: PYTHONPATH="$PWD/src" .venv/bin/python -m pytest -q -p no:cacheprovider
  status: passed
  detail: >-
    Pop!_OS 24.04 LTS on Linux, Python 3.12.12. 3122 passed, 27 skipped in 266.72s (0:04:26)
  head: dff497b3accb162a29d0ec27f8714d2852116447
  base: e5d5166707265922667ac9ec02cdf8bd0db45b75
- command: git archive HEAD coga docs/contexts src .gitignore, then run coga.validate.run and compose_prompt_report
    in the extracted Git checkout
  status: passed
  detail: >-
    Zero validation errors. All 42 active tickets composed using only committed definitions and ticket state.
  head: dff497b3accb162a29d0ec27f8714d2852116447
  base: e5d5166707265922667ac9ec02cdf8bd0db45b75
- command: git diff --no-renames origin/main...HEAD -- coga/tasks and per-file YAML and body comparison
  status: passed
  detail: >-
    All 165 files differ only by the approved field and ref conversions. All 91 frozen PR procedures resolve
    to inline instructions, including the three parked draft-for-human tickets.
  head: dff497b3accb162a29d0ec27f8714d2852116447
  base: e5d5166707265922667ac9ec02cdf8bd0db45b75
- command: PIP_NO_CACHE_DIR=1 .venv/bin/python -m pip wheel --no-build-isolation --no-deps -w "$TMPDIR/review-final-wheel"
    .
  status: passed
  detail: >-
    Wheel built. From the extracted wheel in a separate seeded Git checkout, the packaged step source was absolute
    and repo and ticket sources were checkout-relative. All three paths resolved.
  head: dff497b3accb162a29d0ec27f8714d2852116447
  base: e5d5166707265922667ac9ec02cdf8bd0db45b75
- command: git diff --check origin/main...HEAD
  status: passed
  detail: >-
    No whitespace errors.
  head: dff497b3accb162a29d0ec27f8714d2852116447
  base: e5d5166707265922667ac9ec02cdf8bd0db45b75
- command: Native Windows and macOS release verification
  status: not-run
  detail: >-
    Deferred to release per coga-dev/testing.
```

## Peer review

The owner approved including precisely the 165 schema-only migrations with the code. Before the
correction, a clean cutover with remote ticket state produced 537 errors. The combined commit validates
with zero. The script and attachment refusals and unfrozen-workflow checks have regression coverage.
All 91 migrated open-PR steps retain instructions, including three parked draft-for-human tickets.
PR #1350 supplies the stacked base. Refresh the branch and verification if that merge changes the diff.

## Owner decisions (implement step, 2026-12-10, attended)

These supersede the shim parts of the Description and answer the evaluator.

- **No shim, no compatibility.** Only 5 users: migrate everything now. No
  `legacy_skills.py`, no `script_skill_library` alias, no stub
  `coga/skill-management`, no `legacy-skills` warnings, no gitignore/uninstall
  agent-link keepers. A leftover `skills:` key or `coga/skills/` tree is an
  ordinary error naming the cause.
- **No talk of what is gone.** Docs, topics, prompts and comments describe
  only the current model ("it is just pollution"). No "no longer" text.
- This PR migrates this repo: frozen step `skills:` -> `contexts:` (or
  dropped when the step uses inline text, e.g. `code/open-pr`), drop
  `coga/skill-management` from tickets' `contexts:`, move/delete the local
  `coga/skills/` tree, drop agent links.
- Other users: a few upgrade lines in the PR description; no migration
  command. 04 gets canceled or trimmed to what this PR leaves.
- Base: rebased onto 02 (PR #1350) as one squashed base commit; rebase on
  `main` after 02 merges.
- Kept from design: step `contexts:` under `coga/steps/<old ref>`;
  `Source:` line on ticket/step contexts and `context.md` only (absolute
  path for packaged files); ownership rules -> `coga/context-layout/ownership`;
  interview -> `coga/tickets/authoring/interview`; script refs keep their
  strings, root moves to `workflows/_scripts/`; Dream body resolves its
  definition dir via `resolve_template_source` inline (no new core helper).

## Evaluator review

**Disposition. Revise before implementation.** Step contexts fit the existing
composer, and the move table covers the files on the 02 branch. The gaps are
in what an existing checkout reads and runs between 03 and 04.

### Must fix before implementation

1. **Keep tickets with the retired context readable.** This ticket itself
   attaches `coga/skill-management`. So do the completed skills/01 and
   v1/microkernel/14 tickets. `compose.resolve_prompt_layers` resolves ticket
   contexts before it calls the skill shim, and `validate._check_refs` checks
   these references even on completed tickets. Deleting the topic breaks the
   required self-report and adds validation errors. Choose a transition for
   existing context refs, including those in adopting repos, and test an
   unchanged ticket against the 03 package.
2. **Preserve the repo's procedure overrides.** The proposed map sends
   `code/implement` straight to a new context even if the repo owns
   `skills/code/implement/SKILL.md`. Today `paths.resolve_skill_path` and
   `local_definition_entry` select that file and refuse an incomplete local
   override. Specify precedence when old and new owners coexist. Cover both
   a frozen step and a newly frozen packaged workflow, since the latter has
   only the new ref and would never enter the proposed shim. Assert which
   file supplies the instructions and what happens to a broken override.
3. **Exercise an actual script fork across the upgrade.** The shipped
   `bootstrap/skills/git/ticket-enter/run.py` imports
   `coga.paths.script_skill_library`. An untouched local copy will fail to
   import after the proposed rename. A local `skills/git/_lib/` also has no
   `run.py`, so the proposed fallback silently ignores its Git policy.
   Preserve the old import and whole-directory lookup through 04, or agree
   how those forks are upgraded before 03 runs. Test a pre-03 script with
   its own library. The two existing override tests in
   `tests/test_edge_distribution.py` pass on the review baseline.
4. **Specify the destination for previously attachable bundled refs.**
   Five active, non-parked tickets here have a frozen `skills: [code/open-pr]`
   step, including `warn-when-coga-delete-or-coga-retire-leaves-a-live`.
   The proposed map omits it. `compose._step_layers` takes the explicit
   ref before inline fallback, so adding text to `## open-pr` alone cannot
   fix it. A ticket-wide `coga/blockers/remind` attachment also has no
   corresponding step heading of its own. Give each supported post-02 ref
   a readable destination for either attachment position. Test the actual
   procedure text for these two cases. Specify how create, recurring checks
   and validate continue to refuse genuinely missing refs while issuing
   migration warnings for valid ones.
5. **Cover an in-flight Dream period and its worker overrides.**
   `recurring._create_at_slug` copies `template.body` verbatim. An existing
   period still contains the old phase 1 and 5 lookup commands after its
   template changes. Conversely, the new body would bypass an existing
   `skills/bootstrap/dream/tasks/validate-drift/run.py` override. Specify
   how both select their worker through 04. For the new definition lookup,
   reuse `resolve_template_source` at the edge, or migrate a second real
   caller onto shared code in this PR. `recurring/autofix/ticket.py` already
   handles an absent definition in `draft_command`. Dream alone does not
   meet the shared-core rule in `coga-dev/microkernel`.
6. **Make the exit criteria executable.** `launch._LaunchInvocation._classify_target`
   refuses prompt reports for script targets, including workflow `run:`
   steps selected by `launch_script.script_entry_point`. Require a report
   for agent targets and the existing refusal for script targets. Replace
   the literal “only the shim module may still name skills” check with a
   boundary that allows the legacy keys and shim calls the spec explicitly
   requires in workflow freezing, ticket parsing and validation.

### Optional recommendations

- Include `pyproject.toml` in the move checklist. Its Hatch wheel
  `force-include` explicitly names the deleted `skills/_template` source.
  Inspect the built wheel for Dream's new supporting Markdown as well as
  the workflow scripts.
- Define whether a historical `skills: []` counts as a migration warning.
  `Workflow.freeze()` wrote it for every step without skills. Specify the
  expected warning count for one such step alongside a non-empty one.
