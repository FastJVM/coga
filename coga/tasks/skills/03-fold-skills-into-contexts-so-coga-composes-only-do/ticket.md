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
- coga/skill-management
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
  - name: review-design
    skills: []
    assignee: owner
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
step: 3 (review-design)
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

branch: coga/skills-03-fold-skills-into-contexts-so-coga-comp
base: main
remote: origin

## Design decisions (design step, 2026-12-10, owner present)

- Step procedure: step `contexts:` (one resolver), not a `doc:` field beside
  workflows (a renamed skill resolver) or inline-only (duplication or fewer
  workflows). Cost: procedures live in the contexts tree under `coga/steps/`
  and the refs change, so the shim maps old to new.
- Compat: the shim ships in 03, so 03 can merge before 04. It lives in one
  module (`legacy_skills.py`) for 04 to delete.
- Interview: becomes the context `coga/tickets/authoring/interview`, attached
  by the authoring projection. Cost: it sits in contexts rather than beside
  the command ticket, contrary to the `coga/knowledge` "command ticket owns
  its procedure" row. Accepted because composition only loads contexts.
- Script refs keep their strings and only the root moves, so frozen
  `enter`/`exit`/`run` values and `[session] exit` need no migration.

## Open Questions

1. **Ref namespace for step contexts.** Spec: `coga/steps/<old ref>`
   (`coga/steps/code/implement`). Alternative: children of the workflows
   topic (`coga/workflows/steps/...`). This matters only for naming, but 04's
   map and every workflow file depend on it.
2. **`Source:` line scope.** Spec adds it to ticket contexts, step contexts,
   legacy skills and `context.md`. Should resources and the inline workflow
   section get it too? Spec says no: they have no relative links worth
   resolving.
3. **Packaged absolute paths in prompts.** For packaged contexts the
   `Source:` line is an absolute site-packages path. That is machine-specific
   but stable per install. Acceptable, or render a `coga:` pseudo-path plus a
   lookup command instead?
4. **Ownership extraction target.** Spec puts scan-protocol's Repo identity,
   Rule A and Rule B in a new child topic `coga/context-layout/ownership`,
   because the parent is about 1,870 tokens. The ticket seed said "probably
   `coga/context-layout`". Confirm the child topic.
5. **Shim scope for agent links.** Spec keeps the `.gitignore` entries and
   uninstall's link removal until 04. Fine, or should 03 drop the gitignore
   lines now?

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
